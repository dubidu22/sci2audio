"""The figure, table or formula itself in the player (#293, D-771): which blocks show images
and with what alt text, the crop cache in the project data folder, and the route that serves
them under the D-310 checks."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import struct
import threading
import time
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from cli_helpers import Cli
from epub_maker import Item, make_epub
from pdf_maker import Rect, Text, make_pdf
from test_app_pictures import jpeg
from test_extraction_cover import gif, webp_extended, webp_lossless, webp_lossy
from test_web_player import make, server, work_of
from web_helpers import (
    make_config,
    offline,  # noqa: F401 - fixture
    program,
)

from sci2audio.core import Block, BlockKind, Box, Document, Part, to_data
from sci2audio.extraction import Region, read_epub, read_pdf
from sci2audio.extraction.cover import png
from sci2audio.layout import build_document
from sci2audio.web import OutsideJob, create_app, figures
from sci2audio.web.figures import (
    CACHE_FOLDER,
    Catalog,
    Figures,
    Index,
    cache_name,
    images,
    is_kept,
    prune,
    read_cached,
    write_cached,
)

pytestmark = [pytest.mark.timeout(120), pytest.mark.usefixtures("offline")]

PNG = png(2, 1, b"\x00\x00\x00\xff\xff\xff", 6)
JPEG = jpeg()
CHART = Rect(100, 150, 400, 350)
TABLE_RULE = Rect(100, 500, 400, 501)


def figure_pdf(*more: list[Text | Rect]) -> bytes:
    first = [
        Text("Introduction", 72, 80, size=14),
        Text("Things happen and the chart below shows them.", 72, 100, size=11),
        CHART,
        Text("Figure 1: A chart of things.", 100, 370, size=9),
        Text("More text follows the figure here.", 72, 420, size=11),
    ]
    return make_pdf(first, *more)


def figure_epub(picture: bytes = PNG, media: str = "image/png") -> bytes:
    body = (
        "<h1>One</h1><p>Text before.</p>"
        '<figure><img src="images/fig.png" alt="A chart of things"/>'
        "<figcaption>Figure 1: Things.</figcaption></figure>"
        "<p>Text after.</p><table><tr><td>a</td><td>b</td></tr></table>"
        '<p><img src="images/eq.png" alt=""/></p><p>End.</p>'
    )
    items = [
        Item("f", "images/fig.png", media, content=picture, in_spine=False),
        Item("e", "images/eq.png", "image/png", content=PNG, in_spine=False),
    ]
    return make_epub(
        body, items=items, metadata="<dc:title>T</dc:title><dc:language>en</dc:language>"
    )


def pdf_document(data: bytes | None = None) -> Document:
    return build_document(read_pdf(data or figure_pdf(), "paper.pdf"))


def kinds(document: Document) -> dict[BlockKind, list[int]]:
    found: dict[BlockKind, list[int]] = {}
    for n, block in enumerate(document.blocks):
        found.setdefault(block.kind, []).append(n)
    return found


# ---- which blocks, which regions, which alt text ---------------------------------------------


def test_a_pdf_figure_is_its_parts_box_with_a_margin_and_its_caption_as_alt() -> None:
    document = pdf_document()
    (figure,) = kinds(document)[BlockKind.FIGURE]
    (shown,) = images(document, figure, "Figure 1 is skipped.")
    assert shown.region == Region(1, Box(96, 146, 404, 354))
    assert shown.alt == "Figure 1: A chart of things."
    assert (shown.width, shown.height) == (round(308 * 4 / 3), round(208 * 4 / 3))
    assert shown.ref == ""


def test_a_pdf_crop_knows_its_own_width_in_pixels_before_it_is_rendered() -> None:
    """The figures pane draws its newest picture up to its own pixels (#2463), and takes
    that size before the picture arrives: 308 points at 3 pixels a point."""
    document = pdf_document()
    (figure,) = kinds(document)[BlockKind.FIGURE]
    (shown,) = images(document, figure)
    assert shown.pixels == 924


def test_a_crop_lowered_to_the_pixel_limits_counts_its_lowered_pixels() -> None:
    """A region larger than `REGION_SIDE` or `REGION_PIXELS` allows is rendered at a lower
    scale (`extraction.pdf.region_scale`), and its width counts that."""
    tall = make_pdf(
        [Text("Introduction", 72, 80, size=14), Rect(100, 20, 500, 780)],
    )
    document = pdf_document(tall)
    (figure,) = kinds(document)[BlockKind.FIGURE]
    (shown,) = images(document, figure)
    assert shown.region is not None
    box = shown.region.box
    assert shown.pixels == round((box.x1 - box.x0) * 2000 / (box.y1 - box.y0))


def test_without_a_caption_the_alt_text_is_the_notice() -> None:
    document = pdf_document(make_pdf([Text("Introduction", 72, 80, size=14), CHART]))
    (figure,) = kinds(document)[BlockKind.FIGURE]
    assert [s.alt for s in images(document, figure, "A figure is skipped.")] == [
        "A figure is skipped."
    ]


def test_a_box_is_clipped_to_its_page() -> None:
    document = pdf_document(
        make_pdf([Text("Introduction", 72, 80, size=14), Rect(0, 600, 600, 800)])
    )
    (figure,) = kinds(document)[BlockKind.FIGURE]
    (shown,) = images(document, figure)
    assert shown.region is not None
    assert shown.region.box == Box(0, 596, 600, 800)


def _placeholder(document: Document, kind: BlockKind, items: list[str]) -> Document:
    """`document` with the blocks that hold `items` left out (it has no captions) and one
    block of `kind` made of `items` at its end."""
    blocks = [b for b in document.blocks if not {p.item for p in b.parts} & set(items)]
    assert all(b.describes is None for b in blocks)
    block = Block(kind, "", tuple(Part(item) for item in items))
    return Document(document.content, document.language, (*blocks, block))


def _as(document: Document, index: int, kind: BlockKind) -> Document:
    """`document` with block `index` of another kind."""
    blocks = list(document.blocks)
    blocks[index] = replace(blocks[index], kind=kind)
    return replace(document, blocks=tuple(blocks))


def test_one_image_a_page_at_most_four_in_the_order_the_parts_reach_them() -> None:
    pages = [
        [Text(f"Page {n} says something else.", 72, 80), Rect(100 + 20 * n, 100 + 30 * n, 300, 400)]
        for n in range(6)
    ]
    content = read_pdf(make_pdf(*pages), "paper.pdf")
    base = build_document(content)
    drawings = [page.drawings[0].id for page in content.pages]
    order = [drawings[3], drawings[0], drawings[5], drawings[1], drawings[2], drawings[4]]
    document = _placeholder(base, BlockKind.TABLE, order)
    shown = images(document, len(document.blocks) - 1)
    assert [s.region.page for s in shown if s.region] == [4, 1, 6, 2]
    assert [s.n for s in shown] == [0, 1, 2, 3]


@pytest.mark.parametrize("kind", [BlockKind.FIGURE, BlockKind.TABLE, BlockKind.FORMULA])
def test_every_placeholder_kind_of_a_pdf_shows_its_crop(kind: BlockKind) -> None:
    base = pdf_document()
    (figure,) = kinds(base)[BlockKind.FIGURE]
    (shown,) = images(_as(base, figure, kind), figure)
    assert shown.region == Region(1, Box(96, 146, 404, 354))


def test_code_text_and_out_of_range_blocks_show_nothing() -> None:
    base = pdf_document()
    (figure,) = kinds(base)[BlockKind.FIGURE]
    assert images(_as(base, figure, BlockKind.CODE), figure) == []
    for paragraph in kinds(base)[BlockKind.PARAGRAPH]:
        assert images(base, paragraph) == []
    for index in (-1, len(base.blocks)):
        assert images(base, index) == []


def test_an_epub_figure_shows_its_pictures_and_a_table_keeps_its_text_view() -> None:
    document = build_document(read_epub(figure_epub(), "book.epub"))
    found = kinds(document)
    first, second = found[BlockKind.FIGURE]
    (shown,) = images(document, first, "Figure 1 is skipped.")
    assert (shown.ref, shown.alt, shown.region, shown.width) == (
        "OEBPS/images/fig.png",
        "A chart of things",  # the picture's own alt text first
        None,
        0,
    )
    (plain,) = images(document, second, "A figure is skipped.")
    assert plain.alt == "A figure is skipped."  # no alt, no caption: the notice
    (table,) = found[BlockKind.TABLE]
    assert images(document, table) == []


def test_markdown_and_text_show_nothing() -> None:
    """D-771 Q1: sci2audio keeps the text file only, not the pictures beside it."""
    from sci2audio.extraction import read_markdown

    content = read_markdown(b"# One\n\n![A chart](fig.png)\n\nText.\n", "notes.md")
    document = build_document(content)
    figure = [n for n, b in enumerate(document.blocks) if b.is_placeholder]
    assert figure
    assert all(images(document, n, "x") == [] for n in figure)


def test_a_catalog_answers_for_every_block_from_one_pass() -> None:
    document = pdf_document()
    catalog = Catalog(document)
    assert [catalog.images(n) for n in range(len(document.blocks))] == [
        images(document, n) for n in range(len(document.blocks))
    ]


# ---- the cache -------------------------------------------------------------------------------


def test_a_kept_crop_is_read_back(tmp_path: Path) -> None:
    assert write_cached(tmp_path, "a.png", PNG)
    assert read_cached(tmp_path, "a.png") == PNG
    assert not list((tmp_path / CACHE_FOLDER).glob("*.part"))


def test_the_name_changes_with_what_the_crop_shows() -> None:
    region = Region(1, Box(0, 0, 10, 10))
    names = {
        cache_name("a" * 16, region),
        cache_name("b" * 16, region),
        cache_name("a" * 16, Region(2, Box(0, 0, 10, 10))),
        cache_name("a" * 16, Region(1, Box(0, 0, 10, 11))),
        cache_name("a" * 16, Region(1, Box(0, 0, 10, 10), 2.0)),
    }
    assert len(names) == 5
    assert all(re.fullmatch(r"[0-9a-f]{32}\.png", name) for name in names)


def test_a_project_folder_that_is_gone_is_never_made_again(tmp_path: Path) -> None:
    gone = tmp_path / "project"
    assert not write_cached(gone, "a.png", PNG)
    assert not gone.exists()


@pytest.mark.parametrize("what", ["not-png", "too-large", "folder", "link"])
def test_what_is_not_a_kept_crop_is_not_read(
    tmp_path: Path, what: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    figures_folder = tmp_path / CACHE_FOLDER
    figures_folder.mkdir()
    path = figures_folder / "a.png"
    if what == "not-png":
        path.write_bytes(b"GIF89a")
    elif what == "too-large":
        monkeypatch.setattr(figures, "FILE_LIMIT", 10)
        path.write_bytes(PNG)
    elif what == "folder":
        path.mkdir()
    else:
        outside = tmp_path / "outside.png"
        outside.write_bytes(PNG)
        path.symlink_to(outside)
    assert read_cached(tmp_path, "a.png") is None


def test_a_linked_figures_folder_is_neither_read_nor_written(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "a.png").write_bytes(PNG)
    project = tmp_path / "project"
    project.mkdir()
    (project / CACHE_FOLDER).symlink_to(elsewhere, target_is_directory=True)
    assert read_cached(project, "a.png") is None
    assert not write_cached(project, "b.png", PNG)
    assert not (elsewhere / "b.png").exists()


def test_a_failed_write_keeps_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*_: Any) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(figures.os, "replace", full)
    assert not write_cached(tmp_path, "a.png", PNG)
    assert list((tmp_path / CACHE_FOLDER).iterdir()) == []


def test_the_oldest_crops_go_first_above_the_cap(tmp_path: Path) -> None:
    folder = tmp_path / CACHE_FOLDER
    folder.mkdir()
    for n in range(5):
        path = folder / f"{n}.png"
        path.write_bytes(b"x" * 100)
        os.utime(path, (1000 + n, 1000 + n))
    (folder / "other.txt").write_bytes(b"y" * 1000)  # not a crop: never counted or removed
    prune(folder, 250)
    assert sorted(p.name for p in folder.iterdir()) == ["3.png", "4.png", "other.txt"]
    prune(folder, 250)
    assert sorted(p.name for p in folder.iterdir()) == ["3.png", "4.png", "other.txt"]


def test_a_write_keeps_the_folder_under_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(figures, "CACHE_LIMIT", len(PNG) * 2)
    for n in range(4):
        assert write_cached(tmp_path, f"{n}.png", PNG)
        os.utime(tmp_path / CACHE_FOLDER / f"{n}.png", (1000 + n, 1000 + n))
    assert sorted(p.name for p in (tmp_path / CACHE_FOLDER).iterdir()) == ["2.png", "3.png"]


# ---- serving through the route -----------------------------------------------------------------


def _made(
    tmp_path: Path, data: bytes, name: str = "paper.pdf", **settings: Any
) -> tuple[Any, Any, str]:
    client, config = server(tmp_path)
    made = make(client, data, name, **settings)
    assert made["job"]["state"] == "done", made["job"]
    return client, config, made["doc"]["id"]


def _figure_of(config: Any, doc: str, kind: BlockKind = BlockKind.FIGURE) -> int:
    data = json.loads((work_of(config, doc) / "document.json").read_text(encoding="utf-8"))
    return next(n for n, block in enumerate(data["blocks"]) if block["kind"] == str(kind))


def test_a_pdf_figure_is_served_and_kept(tmp_path: Path) -> None:
    client, config, doc = _made(tmp_path, figure_pdf())
    block = _figure_of(config, doc)
    answer = client.get(f"/api/v1/documents/{doc}/figures/{block}/0")
    assert answer.status_code == 200, answer.text
    assert answer.headers["content-type"] == "image/png"
    assert answer.headers["x-content-type-options"] == "nosniff"
    assert answer.headers["cache-control"] == "no-store"  # as every answer (security.py)
    width, height = struct.unpack(">II", answer.content[16:24])
    assert (width, height) == (924, 624)  # 308 x 208 points at 3 pixels a point
    kept = list((work_of(config, doc) / CACHE_FOLDER).glob("*.png"))
    assert [p.read_bytes() for p in kept] == [answer.content]
    assert client.get(f"/api/v1/documents/{doc}/figures/{block}/0").content == answer.content


def test_a_kept_crop_is_served_without_a_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, config, doc = _made(tmp_path, figure_pdf())
    block = _figure_of(config, doc)
    first = client.get(f"/api/v1/documents/{doc}/figures/{block}/0").content

    def no_child(*_: Any, **__: Any) -> Any:
        raise AssertionError("rendered again")

    monkeypatch.setattr(figures, "extract_pdf_regions", no_child)
    assert client.get(f"/api/v1/documents/{doc}/figures/{block}/0").content == first


def test_one_child_renders_the_next_figures_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pages = [
        [Text(f"Page {n} holds another chart.", 72, 80, size=11), Rect(100, 100 + 40 * n, 400, 350)]
        for n in range(1, 4)
    ]
    client, config, doc = _made(tmp_path, figure_pdf(*pages))
    asked: list[int] = []
    real = figures.extract_pdf_regions

    def counted(path: Path, regions: list[Region]) -> list[bytes | None]:
        asked.append(len(regions))
        return real(path, regions)

    monkeypatch.setattr(figures, "extract_pdf_regions", counted)
    data = json.loads((work_of(config, doc) / "document.json").read_text(encoding="utf-8"))
    blocks = [n for n, b in enumerate(data["blocks"]) if b["kind"] == "figure"]
    assert len(blocks) == 4
    for block in blocks:
        assert client.get(f"/api/v1/documents/{doc}/figures/{block}/0").status_code == 200
    assert asked == [4]


def test_an_epub_picture_is_served_from_the_book(tmp_path: Path) -> None:
    client, config, doc = _made(tmp_path, figure_epub(), "book.epub")
    block = _figure_of(config, doc)
    answer = client.get(f"/api/v1/documents/{doc}/figures/{block}/0")
    assert answer.status_code == 200, answer.text
    assert (answer.headers["content-type"], answer.content) == ("image/png", PNG)
    assert not (work_of(config, doc) / CACHE_FOLDER).exists()  # read from the book each time


@pytest.mark.parametrize(
    ("picture", "kind"),
    [
        pytest.param(gif(30, 20), "image/gif", id="gif"),
        pytest.param(webp_lossy(30, 20), "image/webp", id="webp-lossy"),
        pytest.param(webp_lossless(30, 20), "image/webp", id="webp-lossless"),
        pytest.param(webp_extended(30, 20), "image/webp", id="webp-extended"),
    ],
)
def test_a_gif_or_webp_picture_is_served_as_its_bytes_say(
    tmp_path: Path, picture: bytes, kind: str
) -> None:
    """The manifest calls each of them a PNG; the route answers with the type the bytes
    have (#581)."""
    client, config, doc = _made(tmp_path, figure_epub(picture), "book.epub")
    block = _figure_of(config, doc)
    answer = client.get(f"/api/v1/documents/{doc}/figures/{block}/0")
    assert answer.status_code == 200, answer.text
    assert (answer.headers["content-type"], answer.content) == (kind, picture)
    assert answer.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize(
    ("picture", "media"),
    [
        pytest.param(gif(10_001, 100), "image/gif", id="gif-over-the-limits"),
        pytest.param(webp_extended(5_001, 5_000), "image/webp", id="webp-over-the-limits"),
        pytest.param(b"not an image at all", "image/png", id="mislabelled"),
        pytest.param(
            b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
            "image/svg+xml",
            id="svg",
        ),
    ],
)
def test_a_picture_that_cannot_be_shown_is_not_served(
    tmp_path: Path, picture: bytes, media: str
) -> None:
    client, config, doc = _made(tmp_path, figure_epub(picture, media), "book.epub")
    block = _figure_of(config, doc)
    assert client.get(f"/api/v1/documents/{doc}/figures/{block}/0").status_code == 404


def _not_found(client: Any, address: str) -> None:
    answer = client.get(address)
    assert answer.status_code in (404, 422), (address, answer.status_code)


def test_only_a_placeholders_own_images_are_served(tmp_path: Path) -> None:
    client, config, doc = _made(tmp_path, figure_pdf())
    block = _figure_of(config, doc)
    base = f"/api/v1/documents/{doc}/figures"
    for address in (
        f"{base}/{block}/1",  # one image only
        f"{base}/{block}/-1",
        f"{base}/0/0",  # a heading
        f"{base}/{block + 1}/0",  # its caption
        f"{base}/100000/0",
        f"{base}/{block}/x",
        f"{base}/..%2f..%2fsource/0",
        f"/api/v1/documents/0000000000000000/figures/{block}/0",
        f"/api/v1/documents/cli-{doc}/figures/{block}/0",
    ):
        _not_found(client, address)


def test_a_record_naming_another_document_is_not_used(tmp_path: Path) -> None:
    client, config, doc = _made(tmp_path, figure_pdf())
    block = _figure_of(config, doc)
    record = work_of(config, doc) / "document.json"
    data = json.loads(record.read_text(encoding="utf-8"))
    data["content"]["source"]["sha256"] = "f" * 64
    record.write_text(json.dumps(data), encoding="utf-8")
    _not_found(client, f"/api/v1/documents/{doc}/figures/{block}/0")
    record.write_text("[" * 20_000, encoding="utf-8")  # RecursionError, not a 500
    _not_found(client, f"/api/v1/documents/{doc}/figures/{block}/0")


def test_a_markdown_picture_is_not_served(tmp_path: Path) -> None:
    client, config, doc = _made(tmp_path, b"# One\n\n![A chart](fig.png)\n\nText here.\n", "a.md")
    data = json.loads((work_of(config, doc) / "document.json").read_text(encoding="utf-8"))
    placeholders = [n for n, b in enumerate(data["blocks"]) if b["kind"] == "figure"]
    assert placeholders
    for block in placeholders:
        _not_found(client, f"/api/v1/documents/{doc}/figures/{block}/0")


def test_removing_the_project_removes_its_crops(tmp_path: Path) -> None:
    client, config, doc = _made(tmp_path, figure_pdf())
    block = _figure_of(config, doc)
    assert client.get(f"/api/v1/documents/{doc}/figures/{block}/0").status_code == 200
    assert (work_of(config, doc) / CACHE_FOLDER).is_dir()
    answer = client.delete(f"/api/v1/documents/{doc}", params={"keep_audiobook": "true"})
    assert answer.status_code == 200, answer.text
    assert not work_of(config, doc).exists()
    _not_found(client, f"/api/v1/documents/{doc}/figures/{block}/0")
    assert not work_of(config, doc).exists()


def test_a_removal_during_the_render_is_not_undone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The crop is written only while the project is still there (D-356): a project removed
    while its figures were rendered stays removed, with no folder made again."""
    client, config, doc = _made(tmp_path, figure_pdf())
    block = _figure_of(config, doc)
    real = figures.extract_pdf_regions

    def removed_meanwhile(path: Path, regions: list[Region]) -> list[bytes | None]:
        found = real(path, regions)
        answer = client.delete(f"/api/v1/documents/{doc}", params={"keep_audiobook": "true"})
        assert answer.status_code == 200, answer.text
        return found

    monkeypatch.setattr(figures, "extract_pdf_regions", removed_meanwhile)
    client.get(f"/api/v1/documents/{doc}/figures/{block}/0")
    assert not work_of(config, doc).exists()


def test_a_render_that_fails_answers_404_and_keeps_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, config, doc = _made(tmp_path, figure_pdf())
    block = _figure_of(config, doc)
    monkeypatch.setattr(figures, "extract_pdf_regions", lambda path, regions: [None] * len(regions))
    _not_found(client, f"/api/v1/documents/{doc}/figures/{block}/0")
    assert not list((work_of(config, doc)).glob(f"{CACHE_FOLDER}/*.png"))


def test_requests_for_one_document_wait_for_one_render(tmp_path: Path) -> None:
    """Two requests at once: the second waits for the first's child, then reads the crop."""
    document = pdf_document()
    (block,) = kinds(document)[BlockKind.FIGURE]
    source = tmp_path / "source.pdf"
    source.write_bytes(figure_pdf())
    folder = tmp_path / "project"
    folder.mkdir()
    doc = document.content.source.sha256[:16]
    calls: list[int] = []
    gate = threading.Event()
    real = figures.extract_pdf_regions

    def slow(path: Path, regions: list[Region]) -> list[bytes | None]:
        calls.append(len(regions))
        gate.wait(10)
        return real(path, regions)

    class Still:
        def __init__(self) -> None:
            self.folder = folder

        def __enter__(self) -> Still:
            return self

        def __exit__(self, *_: object) -> None:
            return None

    shown = Figures()
    results: list[Any] = []
    original = figures.extract_pdf_regions
    figures.extract_pdf_regions = slow  # type: ignore[assignment]
    try:
        threads = [
            threading.Thread(
                target=lambda: results.append(
                    shown.image(doc, Index.of(document), block, 0, source, folder, Still)  # type: ignore[arg-type]
                )
            )
            for _ in range(2)
        ]
        for thread in threads:
            thread.start()
        gate.set()
        for thread in threads:
            thread.join(30)
    finally:
        figures.extract_pdf_regions = original  # type: ignore[assignment]
    assert calls == [1]
    assert len(results) == 2
    assert results[0] is not None
    assert results[0] == results[1]


def test_nothing_is_kept_while_a_removal_runs_or_for_another_folder(tmp_path: Path) -> None:
    """The write waits for `unchanged`: while a removal runs it gives None, and a project
    found in another folder (the old root, D-748) is not this one: nothing is kept, even
    though this folder is still there."""
    document = pdf_document()
    (block,) = kinds(document)[BlockKind.FIGURE]
    source = tmp_path / "source.pdf"
    source.write_bytes(figure_pdf())
    folder = tmp_path / "project"
    folder.mkdir()
    doc = document.content.source.sha256[:16]

    class Elsewhere:
        folder = tmp_path / "other"

    for given in (None, Elsewhere()):
        found = Figures().image(
            doc,
            Index.of(document),
            block,
            0,
            source,
            folder,
            lambda given=given: nullcontext(given),
        )
        assert found is not None  # still served
        assert not (folder / CACHE_FOLDER).exists()


# ---- what one request costs (#2461) ---------------------------------------------------------


def _aged(path: Path) -> None:
    """The record as one written a while ago: a file changed in the last two seconds is read
    afresh on every request, as `stat_version` says of every file the server remembers."""
    old = time.time() - 60
    os.utime(path, (old, old))


def _parses(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Counts the parses of a `document.json`, whoever asks for one."""
    from sci2audio.app import audiobook

    parsed: list[int] = []
    real = audiobook.from_data

    def counted(cls: Any, data: Any) -> Any:
        if cls is Document:
            parsed.append(1)
        return real(cls, data)

    monkeypatch.setattr(audiobook, "from_data", counted)
    return parsed


def _figure_blocks(work: Path) -> list[int]:
    data = json.loads((work / "document.json").read_text(encoding="utf-8"))
    return [n for n, block in enumerate(data["blocks"]) if block["kind"] == "figure"]


def test_the_figure_requests_of_one_record_parse_it_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A page of figures asks for each of them, and each asked for the whole document.json
    to be parsed again: 0.7 s an image for a long paper, which held the audio back."""
    client, config, doc = _made(tmp_path, figure_pdf(*_figure_pages()))
    work = work_of(config, doc)
    _aged(work / "document.json")
    blocks = _figure_blocks(work)
    assert len(blocks) == 4
    parsed = _parses(monkeypatch)
    for _ in range(2):
        for block in blocks:
            assert client.get(f"/api/v1/documents/{doc}/figures/{block}/0").status_code == 200
    assert len(parsed) == 1


def test_a_record_written_again_is_never_answered_from_the_old_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A document analysed again replaces its record whole: the new one is read, also where
    it keeps the old one's time and size."""
    client, config, doc = _made(tmp_path, figure_pdf())
    record = work_of(config, doc) / "document.json"
    _aged(record)
    (block,) = _figure_blocks(record.parent)
    address = f"/api/v1/documents/{doc}/figures/{block}/0"
    assert client.get(address).status_code == 200
    parsed = _parses(monkeypatch)
    data = json.loads(record.read_text(encoding="utf-8"))
    data["blocks"][block]["kind"] = "paragraph"  # no longer a figure: nothing to show
    before = record.stat()
    raw = json.dumps(data, separators=(",", ":")).encode()
    assert len(raw) <= before.st_size
    raw = raw.ljust(before.st_size)  # the same size, as JSON allows spaces at its end
    written = record.with_name("document.json.new")
    written.write_bytes(raw)
    os.replace(written, record)
    os.utime(record, ns=(before.st_atime_ns, before.st_mtime_ns))
    after = record.stat()
    assert (after.st_mtime_ns, after.st_size) == (before.st_mtime_ns, before.st_size)
    assert client.get(address).status_code == 404
    assert len(parsed) == 1


def _record(folder: Path, document: Document) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    record = folder / "document.json"
    record.write_text(json.dumps(to_data(document)), encoding="utf-8")
    return record


def test_the_figures_keep_a_few_documents_at_most(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What is kept between requests is bounded: a document past the bound is parsed again
    when it is asked for again."""
    shown = Figures(kept=2)
    document = pdf_document()
    folders = [tmp_path / str(n) for n in range(3)]
    for folder in folders:
        _aged(_record(folder, document))
    parsed = _parses(monkeypatch)
    for folder in folders:
        assert shown.index(folder) is not None
    assert len(parsed) == 3
    assert shown.index(folders[2]) is not None  # the newest is kept
    assert len(parsed) == 3
    assert shown.index(folders[0]) is not None  # the oldest went
    assert len(parsed) == 4
    assert figures.KEPT_DOCUMENTS <= 8  # a small fixed bound by default


def test_a_record_written_just_now_is_read_on_every_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file changed in the last two seconds may be written again in place without its time
    or size telling (`stat_version`): it is read afresh until it has settled."""
    shown = Figures()
    _record(tmp_path, pdf_document())
    parsed = _parses(monkeypatch)
    for _ in range(2):
        assert shown.index(tmp_path) is not None
    assert len(parsed) == 2


def test_a_missing_or_broken_record_gives_no_index(tmp_path: Path) -> None:
    shown = Figures()
    assert shown.index(tmp_path) is None
    (tmp_path / "document.json").write_text("{", encoding="utf-8")
    _aged(tmp_path / "document.json")
    assert shown.index(tmp_path) is None


def test_a_command_line_jobs_figure_requests_parse_its_record_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    job, client, _source = _outside(tmp_path, figure_pdf(*_figure_pages()))
    _aged(job.work / "document.json")
    blocks = _figure_blocks(job.work)
    parsed = _parses(monkeypatch)
    for block in blocks:
        assert client.get(f"/api/v1/documents/{job.id}/figures/{block}/0").status_code == 200
    assert len(parsed) == 1


# ---- the page --------------------------------------------------------------------------------


def test_the_listen_page_shows_the_figure_in_its_notice_box(tmp_path: Path) -> None:
    client, config, doc = _made(tmp_path, figure_pdf())
    block = _figure_of(config, doc)
    page = client.get(f"/documents/{doc}/listen").text
    # its notice box: `beside` while the figures pane draws the item too (#2300)
    box = re.search(rf'<div class="block notice s beside" id="b{block}".*?</div>', page, re.S)
    assert box is not None
    assert (
        f'<img class="figure" src="/api/v1/documents/{doc}/figures/{block}/0"'
        ' alt="Figure 1: A chart of things." width="411" height="277"'
        ' loading="lazy" decoding="async">'
    ) in box[0]
    text, pane = _text_and_pane(page)
    assert text.count('<img class="figure"') == 1
    # and once in its figures pane item, until #2300 takes it out of the text (#2297)
    assert pane.count('<img class="figure"') == 1


def _text_and_pane(page: str) -> tuple[str, str]:
    """The Listen page's text and its figures pane (#2297), which follows the text."""
    text = page.split('id="text"', 1)[1].split('id="figures"', 1)[0]
    pane = page.split('id="figures"', 1)[1].split('id="context"', 1)[0]
    return text, pane


def test_an_epub_picture_has_no_size_on_the_page(tmp_path: Path) -> None:
    client, config, doc = _made(tmp_path, figure_epub(), "book.epub")
    block = _figure_of(config, doc)
    page = client.get(f"/documents/{doc}/listen").text
    assert (
        f'<img class="figure" src="/api/v1/documents/{doc}/figures/{block}/0"'
        ' alt="A chart of things" loading="lazy" decoding="async">'
    ) in page


def test_a_switched_off_category_shows_no_figure(tmp_path: Path) -> None:
    """A figure read as printed text (its category off) has no notice box, so no image in
    the text; its figures pane item still shows it (#2297, spec #2294 decision 4)."""
    client, _config, doc = _made(tmp_path, figure_pdf())
    assert '<img class="figure"' in _text_and_pane(client.get(f"/documents/{doc}/listen").text)[0]
    client2, _config2, doc2 = _made(
        tmp_path / "off", figure_pdf(), switched_off=["tables-and-figures"]
    )
    text, pane = _text_and_pane(client2.get(f"/documents/{doc2}/listen").text)
    assert '<img class="figure"' not in text
    assert pane.count('<img class="figure"') == 1


def _outside(
    tmp_path: Path,
    data: bytes,
    name: str = "paper.pdf",
    *,
    with_source: bool = True,
    beside: Path | None = None,
) -> tuple[OutsideJob, Any, Path]:
    """`convert` makes the audiobook; a server opens it as `sci2audio listen` does (#580).
    `beside` is the file's folder, made already with the pictures it names (#579)."""
    cli = Cli(tmp_path / "cli")
    source = (beside or tmp_path / "in") / name
    source.parent.mkdir(exist_ok=beside is not None)
    source.write_bytes(data)
    out = tmp_path / "book"
    assert cli("convert", source, "-o", out, "-q").code == 0
    job = OutsideJob(
        document=hashlib.sha256(data).hexdigest()[:16],
        name=source.name,
        work=cli.work(source).absolute(),
        folder=out.absolute(),
        source=source.absolute() if with_source else None,
    )
    config = make_config(tmp_path / "server", outside=(job,))
    return job, program(create_app(config), config), source


def _outside_figure(job: OutsideJob) -> int:
    data = json.loads((job.work / "document.json").read_text(encoding="utf-8"))
    return next(n for n, block in enumerate(data["blocks"]) if block["kind"] == "figure")


def test_a_command_line_jobs_pdf_figure_is_shown_in_its_notice_box(tmp_path: Path) -> None:
    """#580: `sci2audio listen` names the file, so its crop is rendered from it."""
    job, client, _source = _outside(tmp_path, figure_pdf())
    block = _outside_figure(job)
    page = client.get(f"/documents/{job.id}/listen")
    assert page.status_code == 200
    box = re.search(rf'<div class="block notice s beside" id="b{block}".*?</div>', page.text, re.S)
    assert box is not None
    assert (
        f'<img class="figure" src="/api/v1/documents/{job.id}/figures/{block}/0"'
        ' alt="Figure 1: A chart of things." width="411" height="277"'
    ) in box[0]
    answer = client.get(f"/api/v1/documents/{job.id}/figures/{block}/0")
    assert answer.status_code == 200, answer.text
    assert answer.headers["content-type"] == "image/png"
    width, height = struct.unpack(">II", answer.content[16:24])
    assert (width, height) == (924, 624)


def test_a_command_line_jobs_epub_picture_is_served_from_the_book(tmp_path: Path) -> None:
    job, client, _source = _outside(tmp_path, figure_epub(), "book.epub")
    block = _outside_figure(job)
    page = client.get(f"/documents/{job.id}/listen").text
    assert (
        f'<img class="figure" src="/api/v1/documents/{job.id}/figures/{block}/0"'
        ' alt="A chart of things" loading="lazy" decoding="async">'
    ) in page
    answer = client.get(f"/api/v1/documents/{job.id}/figures/{block}/0")
    assert answer.status_code == 200, answer.text
    assert (answer.headers["content-type"], answer.content) == ("image/png", PNG)


def test_a_command_line_job_renders_each_crop_on_demand_and_keeps_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No crop is kept for an outside job, so each request renders only its own one."""
    job, client, _source = _outside(tmp_path, figure_pdf(*_figure_pages()))
    asked: list[int] = []
    real = figures.extract_pdf_regions

    def counted(path: Path, regions: list[Region]) -> list[bytes | None]:
        asked.append(len(regions))
        return real(path, regions)

    monkeypatch.setattr(figures, "extract_pdf_regions", counted)
    block = _outside_figure(job)
    for _ in range(2):
        assert client.get(f"/api/v1/documents/{job.id}/figures/{block}/0").status_code == 200
    assert asked == [1, 1]
    assert not list(tmp_path.rglob(CACHE_FOLDER))


@pytest.mark.parametrize("kind", ["changed", "removed"])
def test_a_command_line_job_whose_file_changed_or_went_serves_no_figure(
    tmp_path: Path, kind: str
) -> None:
    job, client, source = _outside(tmp_path, figure_pdf())
    block = _outside_figure(job)
    if kind == "changed":
        source.write_bytes(source.read_bytes() + b"\n% changed\n")
    else:
        source.unlink()
    assert client.get(f"/api/v1/documents/{job.id}/figures/{block}/0").status_code == 404
    page = client.get(f"/documents/{job.id}/listen")
    assert page.status_code == 200
    assert "player-data" in page.text
    assert '<img class="figure"' not in page.text


def test_a_command_line_job_without_its_file_shows_no_figure(tmp_path: Path) -> None:
    """D-771 Q2: without the file there is nothing to render from."""
    job, client, _source = _outside(tmp_path, figure_pdf(), with_source=False)
    block = _outside_figure(job)
    page = client.get(f"/documents/{job.id}/listen")
    assert page.status_code == 200
    assert 'class="block notice s beside"' in page.text  # #2300: the pane draws it too
    assert '<img class="figure"' not in page.text
    assert client.get(f"/api/v1/documents/{job.id}/figures/{block}/0").status_code == 404


@pytest.mark.parametrize(("data", "name"), [(figure_pdf(), "paper.pdf"), (figure_epub(), "b.epub")])
def test_opening_an_outside_job_and_its_figures_writes_nothing_into_its_folders(
    tmp_path: Path, data: bytes, name: str
) -> None:
    """#580: the job's two folders and the file's own stay exactly as they were."""
    job, client, source = _outside(tmp_path, data, name)
    block = _outside_figure(job)

    def snapshot() -> dict[str, tuple[int, int]]:
        return {
            p.relative_to(tmp_path).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns)
            for root in (job.work, job.folder, source.parent)
            for p in [root, *sorted(root.rglob("*"))]
        }

    before = snapshot()
    assert client.get(f"/documents/{job.id}/listen").status_code == 200
    for _ in range(2):
        assert client.get(f"/api/v1/documents/{job.id}/figures/{block}/0").status_code == 200
    assert snapshot() == before


def test_the_source_path_never_leaves_the_server(tmp_path: Path) -> None:
    job, client, source = _outside(tmp_path, figure_pdf())
    block = _outside_figure(job)
    pages = [
        client.get(f"/documents/{job.id}/listen").text,
        client.get("/").text,
        client.get(f"/documents/{job.id}/listen/chapters/0").text,
        client.get(f"/api/v1/documents/{job.id}/figures/{block}/0").headers.__repr__(),
        client.get("/openapi.json").text,
    ]
    for shown in pages:
        assert str(source.parent) not in shown
        assert source.parent.as_posix() not in shown


# ---- #582: lazy images, the EPUB reader, the crops ---------------------------------------


def test_one_document_reads_its_book_once_at_a_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The EPUB reader holds the whole book in memory, so six lazy images asked
    at once read it one after the other, and every answer is still the picture."""
    document = build_document(read_epub(figure_epub(), "book.epub"))
    source = tmp_path / "book.epub"
    source.write_bytes(figure_epub())
    doc = document.content.source.sha256[:16]
    blocks = kinds(document)[BlockKind.FIGURE]
    real = figures.extract_epub_picture
    running = [0]
    most = [0]
    guard = threading.Lock()

    def counted(path: Path, ref: str) -> Any:
        with guard:
            running[0] += 1
            most[0] = max(most[0], running[0])
        try:
            time.sleep(0.05)
            return real(path, ref)
        finally:
            with guard:
                running[0] -= 1

    monkeypatch.setattr(figures, "extract_epub_picture", counted)
    shown = Figures()
    results: list[Any] = []

    def ask(block: int) -> None:
        results.append(
            shown.image(
                doc, Index.of(document), block, 0, source, tmp_path, lambda: nullcontext(None)
            )
        )

    threads = [threading.Thread(target=ask, args=(blocks[n % 2],)) for n in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert most[0] == 1
    assert len(results) == 6
    assert all(result is not None and result.data == PNG for result in results)


def _figure_pages() -> list[list[Text | Rect]]:
    return [
        [Text(f"Page {n} holds another chart.", 72, 80, size=11), Rect(100, 100 + 40 * n, 400, 350)]
        for n in range(1, 4)
    ]


def test_a_miss_does_not_read_the_kept_crops_after_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The crops after the asked one are looked at (`is_kept`), never read."""
    data = figure_pdf(*_figure_pages())
    document = pdf_document(data)
    source = tmp_path / "paper.pdf"
    source.write_bytes(data)
    folder = tmp_path / "project"
    folder.mkdir()
    doc = document.content.source.sha256[:16]
    catalog = Catalog(document)
    first, *later = [
        shown for n in kinds(document)[BlockKind.FIGURE] for shown in catalog.images(n)
    ]
    assert len(later) == 3
    for shown in later:
        assert shown.region is not None
        assert write_cached(folder, cache_name(doc, shown.region), PNG)
    read: list[str] = []
    real_read = figures.read_cached

    def counted(where: Path, name: str) -> bytes | None:
        read.append(name)
        return real_read(where, name)

    rendered: list[int] = []
    real_render = figures.extract_pdf_regions

    def render(path: Path, regions: list[Region]) -> list[bytes | None]:
        rendered.append(len(regions))
        return real_render(path, regions)

    monkeypatch.setattr(figures, "read_cached", counted)
    monkeypatch.setattr(figures, "extract_pdf_regions", render)

    class Here:
        folder = tmp_path / "project"

    found = Figures().image(
        doc, Index.of(document), first.block, 0, source, folder, lambda: nullcontext(Here())
    )
    assert found is not None
    assert first.region is not None
    assert set(read) == {cache_name(doc, first.region)}  # only the asked one is read
    assert rendered == [1]  # the kept ones are not rendered again


def test_is_kept_looks_without_reading(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / CACHE_FOLDER
    folder.mkdir()
    (folder / "a.png").write_bytes(PNG)
    outside = tmp_path / "outside.png"
    outside.write_bytes(PNG)
    (folder / "link.png").symlink_to(outside)
    (folder / "dir.png").mkdir()
    (folder / "big.png").write_bytes(PNG + b"x" * 20)
    monkeypatch.setattr(figures, "FILE_LIMIT", len(PNG) + 10)
    opened: list[object] = []
    real_open = figures.os.open
    monkeypatch.setattr(figures.os, "open", lambda *a, **k: opened.append(a) or real_open(*a, **k))
    assert is_kept(tmp_path, "a.png")
    assert not is_kept(tmp_path, "link.png")
    assert not is_kept(tmp_path, "dir.png")
    assert not is_kept(tmp_path, "big.png")
    assert not is_kept(tmp_path, "missing.png")
    assert not is_kept(tmp_path / "nowhere", "a.png")
    assert opened == []


# ---- #582: links, the batch of crops, EPUB tables -----------------------------------------


def test_a_link_is_not_read_where_the_system_has_no_o_nofollow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On Windows `os.O_NOFOLLOW` does not exist, and the `lstat` check is
    the one guard against a link in place of a kept crop."""
    monkeypatch.delattr(os, "O_NOFOLLOW", raising=False)
    folder = tmp_path / CACHE_FOLDER
    folder.mkdir()
    outside = tmp_path / "outside.png"
    outside.write_bytes(PNG)
    try:
        (folder / "a.png").symlink_to(outside)
    except OSError:  # pragma: no cover - a system that can't make links
        pytest.skip("this system can't make links")
    assert read_cached(tmp_path, "a.png") is None


def test_one_child_renders_at_most_twelve_crops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The batch is the asked crop and the next 11 not kept, never more."""
    pages = [
        [
            Text(f"Page {n} holds chart number {n}.", 72, 80, size=11),
            Rect(100, 100 + 7 * n, 400, 350),
        ]
        for n in range(1, 14)
    ]
    data = figure_pdf(*pages)
    document = pdf_document(data)
    catalog = Catalog(document)
    shown = [s for n in kinds(document)[BlockKind.FIGURE] for s in catalog.images(n)]
    assert len(shown) == 14
    source = tmp_path / "paper.pdf"
    source.write_bytes(data)
    folder = tmp_path / "project"
    folder.mkdir()
    doc = document.content.source.sha256[:16]
    asked: list[list[Region]] = []

    def render(path: Path, regions: list[Region]) -> list[bytes | None]:
        asked.append(list(regions))
        return [PNG] * len(regions)

    monkeypatch.setattr(figures, "extract_pdf_regions", render)

    class Here:
        folder = tmp_path / "project"

    first = shown[0]
    found = Figures().image(
        doc, Index.of(document), first.block, 0, source, folder, lambda: nullcontext(Here())
    )
    assert found is not None
    assert len(asked) == 1
    assert len(asked[0]) == 12
    assert asked[0] == [s.region for s in shown[:12]]


def test_an_epub_table_holding_a_picture_shows_none(tmp_path: Path) -> None:
    """An EPUB table keeps its text view, even when it holds a picture."""
    base = build_document(read_epub(figure_epub(), "book.epub"))
    (figure, *_) = kinds(base)[BlockKind.FIGURE]
    pictures = {p.id for page in base.content.pages for p in page.pictures if p.ref}
    assert images(base, figure)  # as a figure it shows its picture
    document = _as(base, figure, BlockKind.TABLE)
    block = document.blocks[figure]
    assert block.kind is BlockKind.TABLE
    assert block.is_placeholder
    assert {part.item for part in block.parts} & pictures  # the table does reach the picture
    assert images(document, figure, "Table 1 is skipped.") == []
    client, config, doc = _made(tmp_path, figure_epub(), "book.epub")
    stored = _figure_of(config, doc)
    address = f"/api/v1/documents/{doc}/figures/{stored}/0"
    assert client.get(address).status_code == 200
    record = work_of(config, doc) / "document.json"
    data = json.loads(record.read_text(encoding="utf-8"))
    data["blocks"][stored]["kind"] = str(BlockKind.TABLE)
    record.write_text(json.dumps(data), encoding="utf-8")
    _not_found(client, address)


# ---- a Markdown file's pictures, kept by the command line (#579) ----------------------------

MARKDOWN = (
    b"# Paper\n\nThings happen and the chart shows them.\n\n![A chart of things](chart.png)\n\n"
    b"More text follows.\n\n![Not a picture](notes.png)\n\nThe end.\n"
)


def _outside_markdown(tmp_path: Path) -> tuple[OutsideJob, Any, Path]:
    beside = tmp_path / "in"
    beside.mkdir()
    (beside / "chart.png").write_bytes(PNG)
    (beside / "notes.png").write_bytes(b"plain text")
    return _outside(tmp_path, MARKDOWN, "paper.md", beside=beside)


def _markdown_figures(job: OutsideJob) -> list[int]:
    data = json.loads((job.work / "document.json").read_text(encoding="utf-8"))
    return [n for n, block in enumerate(data["blocks"]) if block["kind"] == "figure"]


def test_a_command_line_markdown_files_picture_shows_with_its_alt_text(tmp_path: Path) -> None:
    job, client, _source = _outside_markdown(tmp_path)
    chart, notes = _markdown_figures(job)
    page = client.get(f"/documents/{job.id}/listen").text
    assert (
        f'<img class="figure" src="/api/v1/documents/{job.id}/figures/{chart}/0"'
        ' alt="A chart of things" loading="lazy" decoding="async">'
    ) in page
    assert f"/figures/{notes}/" not in page  # left out when it was copied: only its notice
    answer = client.get(f"/api/v1/documents/{job.id}/figures/{chart}/0")
    assert answer.status_code == 200, answer.text
    assert (answer.headers["content-type"], answer.content) == ("image/png", PNG)
    assert client.get(f"/api/v1/documents/{job.id}/figures/{notes}/0").status_code == 404


def test_a_command_line_markdown_file_changed_since_shows_no_picture(tmp_path: Path) -> None:
    job, client, source = _outside_markdown(tmp_path)
    chart, _notes = _markdown_figures(job)
    source.write_bytes(MARKDOWN + b"\nchanged\n")
    assert '<img class="figure"' not in client.get(f"/documents/{job.id}/listen").text
    assert client.get(f"/api/v1/documents/{job.id}/figures/{chart}/0").status_code == 404


def test_opening_a_command_line_markdown_job_writes_nothing(tmp_path: Path) -> None:
    job, client, source = _outside_markdown(tmp_path)
    chart, _notes = _markdown_figures(job)

    def snapshot() -> dict[str, tuple[int, int]]:
        return {
            p.relative_to(tmp_path).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns)
            for root in (job.work, job.folder, source.parent)
            for p in [root, *sorted(root.rglob("*"))]
        }

    before = snapshot()
    assert client.get(f"/documents/{job.id}/listen").status_code == 200
    assert client.get(f"/api/v1/documents/{job.id}/figures/{chart}/0").status_code == 200
    assert snapshot() == before


def test_an_uploaded_markdown_file_shows_no_picture_even_where_a_copy_is_kept(
    tmp_path: Path,
) -> None:
    """An upload carries no path (#579): its project shows none, as before, also when the
    command line kept the same file's pictures in the same project folder."""
    from sci2audio.app.pictures import PICTURES_FOLDER, picture_name

    client, config, doc = _made(tmp_path, MARKDOWN, "paper.md")
    work = work_of(config, doc)
    (work / PICTURES_FOLDER).mkdir()
    (work / PICTURES_FOLDER / picture_name(doc, "chart.png")).write_bytes(PNG)
    block = _figure_of(config, doc)
    assert '<img class="figure"' not in client.get(f"/documents/{doc}/listen").text
    assert client.get(f"/api/v1/documents/{doc}/figures/{block}/0").status_code == 404


# ---- the pictures a Markdown file holds itself, as data: addresses (#1121) ------------------


def _data(data: bytes, kind: str) -> bytes:
    return f"data:{kind};base64,{base64.b64encode(data).decode()}".encode()


SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'
EMBEDDED = (
    b"# Paper\n\nThings happen and the chart shows them.\n\n![A chart of things]("
    + _data(PNG, "image/png")
    + b")\n\nA photo follows the chart.\n\n![A photo of things]("
    + _data(JPEG, "image/jpeg")
    + b')\n\nA drawing follows the photo.\n\n<img alt="A drawing" src="'
    + _data(SVG, "image/svg+xml")
    + b'">\n\nThe end.\n'
)


def _figures_of(work: Path) -> list[int]:
    data = json.loads((work / "document.json").read_text(encoding="utf-8"))
    return [n for n, block in enumerate(data["blocks"]) if block["kind"] == "figure"]


def test_an_uploaded_markdown_files_data_pictures_show_with_their_alt_text(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A `data:` picture travels in the text, so an upload keeps it: the PNG and the JPEG
    show in their notice boxes; the SVG is left out, named with why, and shows its notice."""
    from sci2audio.app import pictures

    with caplog.at_level("WARNING", logger="sci2audio.web.tasks"):
        client, config, doc = _made(tmp_path, EMBEDDED, "paper.md")
    work = work_of(config, doc)
    chart, photo, drawing = _figures_of(work)
    page = client.get(f"/documents/{doc}/listen").text
    for block, alt in ((chart, "A chart of things"), (photo, "A photo of things")):
        assert (
            f'<img class="figure" src="/api/v1/documents/{doc}/figures/{block}/0"'
            f' alt="{alt}" loading="lazy" decoding="async">'
        ) in page
    assert f"/figures/{drawing}/" not in page
    answer = client.get(f"/api/v1/documents/{doc}/figures/{chart}/0")
    assert answer.status_code == 200, answer.text
    assert (answer.headers["content-type"], answer.content) == ("image/png", PNG)
    assert answer.headers["x-content-type-options"] == "nosniff"
    answer = client.get(f"/api/v1/documents/{doc}/figures/{photo}/0")
    assert (answer.headers["content-type"], answer.content) == ("image/jpeg", JPEG)
    assert client.get(f"/api/v1/documents/{doc}/figures/{drawing}/0").status_code == 404
    assert client.get(f"/api/v1/documents/{doc}/figures/{chart}/1").status_code == 404
    assert len(list((work / pictures.PICTURES_FOLDER).iterdir())) == 2
    left_out = [r.getMessage() for r in caplog.records if "left out of the player" in r.message]
    assert len(left_out) == 1
    assert "data:image/svg+xml;base64," in left_out[0]
    assert left_out[0].endswith(pictures.NOT_A_PICTURE)


def test_an_uploaded_markdown_file_without_data_pictures_makes_no_pictures_folder(
    tmp_path: Path,
) -> None:
    from sci2audio.app.pictures import PICTURES_FOLDER

    _client, config, doc = _made(tmp_path, MARKDOWN, "paper.md")
    assert not (work_of(config, doc) / PICTURES_FOLDER).exists()


def test_a_command_line_markdown_files_data_pictures_show_too(tmp_path: Path) -> None:
    job, client, _source = _outside(tmp_path, EMBEDDED, "paper.md")
    chart, photo, drawing = _figures_of(job.work)
    page = client.get(f"/documents/{job.id}/listen").text
    assert f'src="/api/v1/documents/{job.id}/figures/{chart}/0" alt="A chart of things"' in page
    assert f"/figures/{drawing}/" not in page
    answer = client.get(f"/api/v1/documents/{job.id}/figures/{photo}/0")
    assert answer.status_code == 200, answer.text
    assert (answer.headers["content-type"], answer.content) == ("image/jpeg", JPEG)
    assert client.get(f"/api/v1/documents/{job.id}/figures/{drawing}/0").status_code == 404
