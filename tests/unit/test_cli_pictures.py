"""`script` and `convert` keep the pictures a Markdown file names for the player (#579), and
say which they left out and why; a picture that can't be kept never stops the job."""

from __future__ import annotations

import errno
import hashlib
import os
from pathlib import Path

import pytest
from cli_helpers import Cli
from test_app_pictures import PNG, jpeg

from sci2audio.app import files, pictures
from sci2audio.app.pictures import PICTURES_FOLDER, has_picture, picture_name, read_picture

pytestmark = pytest.mark.timeout(120)

TEXT = (
    "# Paper\n\nThings happen and the chart shows them.\n\n![A chart of things](chart.png)\n\n"
    "A photo follows.\n\n![A photo](pics/photo.jpg)\n\n![Not here](gone.png)\n\nThe end.\n"
)


def paper(folder: Path, text: str = TEXT) -> Path:
    folder.mkdir(parents=True)
    (folder / "chart.png").write_bytes(PNG)
    (folder / "pics").mkdir()
    (folder / "pics" / "photo.jpg").write_bytes(jpeg())
    source = folder / "paper.md"
    source.write_text(text, encoding="utf-8")
    return source


def doc_of(source: Path) -> str:
    return hashlib.sha256(source.read_bytes()).hexdigest()[:16]


@pytest.mark.parametrize("command", ["script", "convert"])
def test_the_command_line_keeps_a_markdown_files_pictures(tmp_path: Path, command: str) -> None:
    cli = Cli(tmp_path / "cli")
    source = paper(tmp_path / "in")
    result = cli(command, source, "-o", tmp_path / "out", "-q")
    assert result.code == 0, result.err
    work, doc = cli.work(source), doc_of(source)
    assert read_picture(work, doc, "chart.png") == (PNG, "image/png")
    assert read_picture(work, doc, "pics/photo.jpg") == (jpeg(), "image/jpeg")
    assert len(list((work / PICTURES_FOLDER).iterdir())) == 2
    assert f"the picture 'gone.png' is left out of the player: {pictures.MISSING}" in result.err
    assert "chart.png" not in result.err


def test_a_markdown_file_without_pictures_runs_as_before(tmp_path: Path) -> None:
    cli = Cli(tmp_path / "cli")
    (tmp_path / "in").mkdir()
    source = tmp_path / "in" / "plain.md"
    source.write_text("# Plain\n\nJust some text.\n", encoding="utf-8")
    result = cli("script", source, "-o", tmp_path / "out", "-q")
    assert result.code == 0, result.err
    assert "picture" not in result.err
    assert not (cli.work(source) / PICTURES_FOLDER).exists()


def test_a_full_disk_leaves_the_document_readable_without_that_picture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli = Cli(tmp_path / "cli")
    source = paper(tmp_path / "in")
    real = files._write_partial

    def full(partial: Path, content: str | bytes) -> None:
        if content == PNG:
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(partial))
        real(partial, content)

    monkeypatch.setattr(files, "_write_partial", full)
    result = cli("script", source, "-o", tmp_path / "out", "-q")
    assert result.code == 0, result.err
    assert "the picture 'chart.png' is left out of the player: it could not be kept" in result.err
    assert (tmp_path / "out" / "paper.script.txt").exists()
    work, doc = cli.work(source), doc_of(source)
    assert read_picture(work, doc, "chart.png") is None
    assert read_picture(work, doc, "pics/photo.jpg") is not None
    assert [p.name for p in (work / PICTURES_FOLDER).iterdir()] == [
        picture_name(doc, "pics/photo.jpg")
    ]


def test_a_picture_removed_after_the_file_was_read_is_left_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The job lists the pictures as it reads the file; one gone before it is copied is
    named, and the rest are kept."""
    cli = Cli(tmp_path / "cli")
    source = paper(tmp_path / "in")
    real = pictures.keep_pictures

    def removed_first(*args: object, **kwargs: object) -> pictures.KeptPictures:
        (tmp_path / "in" / "chart.png").unlink()
        return real(*args, **kwargs)  # type: ignore[arg-type]

    import sci2audio.cli

    monkeypatch.setattr(sci2audio.cli, "keep_pictures", removed_first)
    result = cli("script", source, "-o", tmp_path / "out", "-q")
    assert result.code == 0, result.err
    assert f"the picture 'chart.png' is left out of the player: {pictures.MISSING}" in result.err
    assert read_picture(cli.work(source), doc_of(source), "pics/photo.jpg") is not None


def test_convert_writing_only_the_script_keeps_the_pictures_too(tmp_path: Path) -> None:
    """A finished audiobook in place: `convert --with-script` writes only the script and
    report (#115), and still keeps the pictures."""
    cli = Cli(tmp_path / "cli")
    source = paper(tmp_path / "in")
    assert cli("convert", source, "-o", tmp_path / "out", "-q").code == 0
    work, doc = cli.work(source), doc_of(source)
    for copy in (work / PICTURES_FOLDER).iterdir():
        copy.unlink()
    result = cli("convert", source, "-o", tmp_path / "out", "-q", "--with-script")
    assert result.code == 0, result.err
    assert "only its script and report were written" in result.out
    assert read_picture(work, doc, "chart.png") == (PNG, "image/png")


def test_the_command_line_keeps_data_pictures_and_names_those_left_out(tmp_path: Path) -> None:
    """#1121: a picture the file holds as a `data:` address is kept as one beside it is; an
    SVG is left out by the start of its address, and pictures that can't be paired without
    a guess are left out together."""
    import base64

    def uri(data: bytes, kind: str) -> str:
        return f"data:{kind};base64,{base64.b64encode(data).decode()}"

    svg = uri(b"<svg xmlns='http://www.w3.org/2000/svg'/>", "image/svg+xml")
    text = (
        f"# Paper\n\nThings happen.\n\n![A chart]({uri(PNG, 'image/png')})\n\n"
        f'More things happen.\n\n<img alt="A drawing" src="{svg}">\n\nThe end.\n'
    )
    cli = Cli(tmp_path / "cli")
    source = paper(tmp_path / "in", text)
    result = cli("script", source, "-o", tmp_path / "out", "-q")
    assert result.code == 0, result.err
    work, doc = cli.work(source), doc_of(source)
    assert read_picture(work, doc, "data:p1-i1") == (PNG, "image/png")
    assert len(list((work / PICTURES_FOLDER).iterdir())) == 1
    assert (
        f"warning: the picture '{svg[:40]}…' is left out of the player: {pictures.NOT_A_PICTURE}"
    ) in result.err

    source.write_text(text + '\n<img alt="Nothing">\n', encoding="utf-8")
    result = cli("script", source, "-o", tmp_path / "out2", "-q")
    assert result.code == 0, result.err
    assert (
        "warning: the pictures the file holds as data: addresses are left out of the player: "
        + pictures.unpaired(2, 3)
    ) in result.err
    assert not has_picture(cli.work(source), doc_of(source), "data:p1-i1")
