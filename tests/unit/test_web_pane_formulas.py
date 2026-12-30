"""An EPUB's formula drawn as a formula (#2474, part of #2343).

A FORMULA block of one line in an EPUB shows the MathML the book holds, rebuilt from
allow-lists (`extraction.mathml`), in its pane item, its notice box and the box of a formula
skipped silently; its text stays in the fold. The book is read again when the page is drawn,
once per book and set of lines (`Formulas`), and paired by proof: a file or a line that
differs from the record draws nothing and the page opens with the text.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from epub_maker import make_epub
from test_web_figures import _outside, kinds
from test_web_listen_growing import fragment, start_growing
from test_web_player import make, readalong, record, server
from web_helpers import offline, wait  # noqa: F401 - fixture

from sci2audio.core import Block, BlockKind, Document, Part
from sci2audio.extraction import read_epub, read_markdown
from sci2audio.layout import build_document
from sci2audio.web import figures as figures_module
from sci2audio.web.figures import Formulas, formula_lines
from sci2audio.web.player import PaneItem, PlayerView, build_view

pytestmark = [pytest.mark.timeout(120), pytest.mark.usefixtures("offline")]

FRACTION = "<mfrac><mi>a</mi><mi>b</mi></mfrac><mo>=</mo><msup><mi>x</mi><mn>2</mn></msup>"
DRAWN = (
    '<math display="block"><mfrac><mi>a</mi><mi>b</mi></mfrac><mo>=</mo><msup><mi>x</mi>'
    "<mn>2</mn></msup></math>"
)
NUMBERED = "<mi>y</mi><mo>=</mo><mn>1</mn><mspace width='2em'/><mtext> (2)</mtext>"
BODY = (
    "<h1>One</h1><p>Text before the formula.</p>"
    f"<p><math>{FRACTION}</math></p>"
    "<p>Text after the formula.</p>"
    f"<p><math>{NUMBERED}</math></p>"
    "<p>Text after the second one.</p>"
)
METADATA = "<dc:title>T</dc:title><dc:language>en</dc:language>"


def formula_epub(body: str = BODY) -> bytes:
    return make_epub(body, metadata=METADATA)


def items(view: PlayerView) -> dict[int, PaneItem]:
    found: dict[int, PaneItem] = {}
    for chapter in view.chapters:
        found.update(chapter.items)
    return found


def view_of(document: Document, **kw: Any) -> PlayerView:
    spans = [
        (n, 0, len(block.text))
        for n, block in enumerate(document.blocks)
        if block.kind is not BlockKind.FURNITURE
    ]
    return build_view(document, record(chunks=len(spans)), readalong(spans), **kw)


def epub_document(data: bytes | None = None) -> Document:
    return build_document(read_epub(data or formula_epub(), "book.epub"))


# ---- which lines are asked for and what an item holds --------------------------------------


def test_only_an_epubs_formula_blocks_of_one_line_are_asked_for() -> None:
    document = epub_document()
    first, second = kinds(document)[BlockKind.FORMULA]
    lines = formula_lines(document)
    assert lines == {
        document.blocks[first].parts[0].item: "a\u2215b = x^2",
        document.blocks[second].parts[0].item: "y = 1 (2)",
    }
    markdown = build_document(read_markdown(b"# One\n\n$$\nx^2\n$$\n\nText.\n", "a.md"))
    assert kinds(markdown)[BlockKind.FORMULA]
    assert formula_lines(markdown) == {}  # MathML or TeX typed into Markdown keeps its text


def test_a_formula_is_asked_for_whose_number_or_stop_has_a_line_of_its_own() -> None:
    maths = f'<math display="block">{FRACTION}</math>'
    body = f"<h1>One</h1><p>So {maths}. By</p><div>{maths}</div><div>(2)</div><p>it holds.</p>"
    document = epub_document(formula_epub(body))
    first, second = kinds(document)[BlockKind.FORMULA]
    lines = [document.blocks[n].parts[0].item for n in (first, second)]
    assert formula_lines(document) == {lines[0]: "a\u2215b = x^2.", lines[1]: "a\u2215b = x^2"}
    found = items(view_of(document, maths=dict.fromkeys(lines, DRAWN)))
    assert [found[n].maths for n in (first, second)] == [DRAWN, DRAWN]
    # the number printed before it: the formula's line is not the block's first
    leading = epub_document(formula_epub(f"<h1>One</h1><div>(2)</div><div>{maths}</div>"))
    (only,) = kinds(leading)[BlockKind.FORMULA]
    line = leading.blocks[only].parts[1].item
    assert formula_lines(leading) == {line: "a\u2215b = x^2"}
    assert items(view_of(leading, maths={line: DRAWN}))[only].maths == DRAWN


def test_a_record_with_words_beside_its_formula_asks_for_nothing() -> None:
    """As layout kept the words after a line break before #2479: they would not be shown."""
    body = f"<h1>One</h1><p><math>{FRACTION}</math><br/>so it is</p>"
    document = epub_document(formula_epub(body))
    (n,) = kinds(document)[BlockKind.FORMULA]
    formula, words = document.blocks[n : n + 2]
    text = f"{formula.text}\n"
    parts = (*formula.parts, Part(words.parts[0].item, len(text)))
    joined = Block(BlockKind.FORMULA, text + words.text, parts)
    older = replace(document, blocks=(*document.blocks[:n], joined), sections=())
    assert formula_lines(older) == {}


def test_a_formula_numbered_beside_it_is_drawn_in_the_pane_and_the_notice_box(
    tmp_path: Path,
) -> None:
    maths = f'<math display="block">{FRACTION}</math>'
    body = f"<h1>One</h1><p>We have {maths} (2), so it holds.</p><p>{maths} (3).</p>"
    client, _config = server(tmp_path)
    with client:
        made = make(client, formula_epub(body), "book.epub")
        assert made["job"]["state"] == "done", made["job"]
        page = client.get(f"/documents/{made['doc']['id']}/listen").text
        for where in (pane_of(page), text_of(page)):
            first, second = math_boxes(where)
            assert 'aria-label="Formula"' in first  # "(2), so it holds" is no number alone
            assert 'aria-label="Formula 3"' in second
            assert first.count(DRAWN) == second.count(DRAWN) == 1
        assert "so it holds." in text_of(page)


def aligned(*rows: tuple[str, str, str]) -> str:
    """An equation table as LaTeXML writes one: two cells of maths a row, and a number."""
    cells = "<td><math>{}</math></td><td><math><mo>=</mo>{}</math></td><td><span>{}</span></td>"
    return f"<table><tbody>{''.join(f'<tr>{cells.format(*row)}</tr>' for row in rows)}</table>"


def test_a_formula_of_several_cells_is_drawn_in_the_pane_and_the_notice_box(
    tmp_path: Path,
) -> None:
    half = "<mfrac><mi>a</mi><mn>2</mn></mfrac>"
    table = aligned(("<mi>y</mi>", half, "(4)"), ("<mi>z</mi>", "<mi>b</mi>", "(5)"))
    body = f"<h1>One</h1><p>We have</p>{table}<p>so it holds.</p>"
    client, _config = server(tmp_path)
    with client:
        made = make(client, formula_epub(body), "book.epub")
        assert made["job"]["state"] == "done", made["job"]
        page = client.get(f"/documents/{made['doc']['id']}/listen").text
    cell = '<mtd displaystyle="true"><mrow>'
    row = f"<mtr>{cell}<mi>y</mi></mrow></mtd>{cell}<mo>=</mo>{half}</mrow></mtd></mtr>"
    for where in (pane_of(page), text_of(page)):
        first, second = math_boxes(where)
        assert 'aria-label="Formula 4"' in first
        assert 'aria-label="Formula 5"' in second
        assert first.count(f'<math display="block"><mtable>{row}</mtable></math>') == 1
        assert second.count("<mtr>") == 1


def test_an_items_formula_is_its_lines_markup() -> None:
    document = epub_document()
    first, second = kinds(document)[BlockKind.FORMULA]
    line = document.blocks[first].parts[0].item
    found = items(view_of(document, maths={line: DRAWN}))
    assert found[first].maths == DRAWN
    assert found[second].maths == ""
    assert found[first].printed == "a\u2215b = x^2"  # the text found in the file stays
    assert items(view_of(document))[first].maths == ""  # none given, none drawn


# ---- reading the book again, once (decisions 1 to 3) ------------------------------------------


class Counted:
    """`extract_epub_formulas`, counting its calls; `hold` keeps each call waiting."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls = 0
        self.hold = threading.Event()
        self.hold.set()
        self.real = figures_module.extract_epub_formulas
        monkeypatch.setattr(figures_module, "extract_epub_formulas", self)

    def __call__(self, *args: Any) -> dict[str, str] | None:
        self.calls += 1
        self.hold.wait(10)
        return self.real(*args)


def book_file(tmp_path: Path, data: bytes | None = None) -> tuple[Path, Document]:
    data = data or formula_epub()
    path = tmp_path / "book.epub"
    path.write_bytes(data)
    return path, epub_document(data)


def test_a_book_is_read_once_and_again_for_other_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    counted = Counted(monkeypatch)
    path, document = book_file(tmp_path)
    formulas = Formulas()
    found = formulas.of("doc", path, document)
    first = document.blocks[kinds(document)[BlockKind.FORMULA][0]].parts[0].item
    assert found[first] == DRAWN
    assert formulas.of("doc", path, document) == found
    assert counted.calls == 1
    # the same file analysed again with other formula lines is read again
    fewer = epub_document(formula_epub(BODY.replace(f"<p><math>{NUMBERED}</math></p>", "")))
    assert formulas.of("doc", path, fewer) == {}  # its line has other text: no pairing
    assert counted.calls == 2


def test_a_book_without_a_formula_block_is_never_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    counted = Counted(monkeypatch)
    path, document = book_file(tmp_path, make_epub("<h1>One</h1><p>Text.</p>", metadata=METADATA))
    assert Formulas().of("doc", path, document) == {}
    assert Formulas().of("doc", None, epub_document()) == {}
    assert counted.calls == 0


def test_two_loads_at_once_read_the_book_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    counted = Counted(monkeypatch)
    counted.hold.clear()
    path, document = book_file(tmp_path)
    formulas = Formulas()
    results: list[dict[str, str]] = []
    threads = [
        threading.Thread(target=lambda: results.append(formulas.of("doc", path, document)))
        for _ in range(2)
    ]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + 10
    while counted.calls == 0:
        # clock-bound: the wait loop's way out; the first read starts at once
        assert time.monotonic() < deadline
        time.sleep(0.01)
    counted.hold.set()
    for thread in threads:
        thread.join(10)
    assert counted.calls == 1
    assert len(results) == 2
    assert results[0] == results[1] != {}


def test_a_failed_read_is_not_kept_and_the_next_one_draws(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    counted = Counted(monkeypatch)
    path, document = book_file(tmp_path)
    data = path.read_bytes()
    formulas = Formulas()
    path.unlink()
    assert formulas.of("doc", path, document) == {}
    path.write_bytes(b"another file")
    assert formulas.of("doc", path, document) == {}
    path.write_bytes(data)
    assert formulas.of("doc", path, document) != {}
    assert counted.calls == 3


def test_at_most_four_books_are_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    counted = Counted(monkeypatch)
    path, document = book_file(tmp_path)
    formulas = Formulas()
    for n in range(5):
        formulas.of(f"doc{n}", path, document)
    assert formulas.kept() == 4
    formulas.of("doc0", path, document)  # the least recently used went first
    assert counted.calls == 6


def test_any_failure_to_read_gives_no_formulas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any) -> None:
        raise RuntimeError("the reader failed")

    monkeypatch.setattr(figures_module, "extract_epub_formulas", broken)
    path, document = book_file(tmp_path)
    assert Formulas().of("doc", path, document) == {}


# ---- the page --------------------------------------------------------------------------------


def math_boxes(html: str) -> list[str]:
    """Each drawn formula: its box and the fold after it."""
    return re.findall(
        r'<div class="math-box"[^>]*>.*?</div></div>\s*<details>.*?</details>', html, re.S
    )


def text_of(page: str) -> str:
    return page.split('id="text"', 1)[1].split('id="figures"', 1)[0]


def pane_of(page: str) -> str:
    return page.split('id="figures"', 1)[1].split('id="context"', 1)[0]


@pytest.mark.parametrize(
    ("language", "names", "found"),
    [
        ("en", ("Formula", "Formula 2"), "Text found in the file"),
        ("de", ("Formel", "Formel 2"), "In der Datei gefundener Text"),
    ],
)
def test_the_pane_item_and_the_notice_box_draw_the_formula(
    tmp_path: Path, language: str, names: tuple[str, str], found: str
) -> None:
    client, _config = server(tmp_path)
    with client:
        client.cookies.set("sci2audio-language", language)
        made = make(client, formula_epub(), "book.epub")
        assert made["job"]["state"] == "done", made["job"]
        page = client.get(f"/documents/{made['doc']['id']}/listen").text
        pane, text = pane_of(page), text_of(page)
        for where in (pane, text):
            first, second = math_boxes(where)
            assert first.startswith(
                f'<div class="math-box" role="group" aria-label="{names[0]}" lang="{language}">'
                f'<div lang="en" translate="no">{DRAWN}</div></div>'
            ), first
            assert f'aria-label="{names[1]}"' in second
            assert f'<summary lang="{language}">{found}</summary>' in first
            assert "a\u2215b = x^2</p></details>" in first
        # The formula stays outside the play button, which names the item and the action.
        action = "Play from here" if language == "en" else "Ab hier abspielen"
        assert re.search(
            r'<button type="button" class="pane-play"[^>]*>[^<]*<span[^>]*>'
            rf"{names[0]}</span>\s*<small[^>]*><svg[^>]*>.*?</svg>{action}</small></button>",
            pane,
        )
        assert pane.count('class="math-box"') == 2


def test_a_formula_skipped_silently_draws_it_in_its_box(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        made = make(client, formula_epub(), "book.epub", skipped_silently=["formulas"])
        assert made["job"]["state"] == "done", made["job"]
        page = client.get(f"/documents/{made['doc']['id']}/listen").text
        text = text_of(page)
        assert 'class="block notice silent' in text
        assert len(math_boxes(text)) == 2


def test_a_formula_read_as_printed_keeps_its_text_and_its_item_is_drawn(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        made = make(client, formula_epub(), "book.epub", switched_off=["formulas"])
        assert made["job"]["state"] == "done", made["job"]
        page = client.get(f"/documents/{made['doc']['id']}/listen").text
        text = text_of(page)
        assert "math-box" not in text
        assert re.search(r'<p class="block formula s"[^>]*><span class="s"', text) or (
            '<p class="block formula' in text
        )
        assert len(math_boxes(pane_of(page))) == 2


def test_a_changed_project_file_draws_no_formula_and_the_page_still_opens(
    tmp_path: Path,
) -> None:
    client, _config = server(tmp_path)
    with client:
        made = make(client, formula_epub(), "book.epub")
        assert made["job"]["state"] == "done", made["job"]
        doc = made["doc"]["id"]
        state = client.app.state.sci2audio
        source = state.store.get(doc).source
        data = source.read_bytes()
        source.write_bytes(b"not the book")
        page = client.get(f"/documents/{doc}/listen")
        assert page.status_code == 200
        assert "math-box" not in page.text
        assert "a\u2215b = x^2" in page.text  # the text, as before
        source.write_bytes(data)
        assert len(math_boxes(pane_of(client.get(f"/documents/{doc}/listen").text))) == 2


def test_a_chapter_that_arrives_draws_its_formulas(tmp_path: Path) -> None:
    body = (
        "<h1>One</h1><p>Words.</p>"
        f"<p><math>{FRACTION}</math></p>"
        "<h1>Two</h1><p>More words.</p>"
        "<h1>Three</h1><p>It worked well.</p>"
    )
    book = start_growing(tmp_path, data=formula_epub(body), name="book.epub")
    try:
        page = book.page()
        assert len(math_boxes(pane_of(page))) == 1
        found = fragment(book, 0).json()
        assert len(math_boxes(found["pane"])) == 1
        assert len(math_boxes(found["html"])) == 1
    finally:
        book.gate.set()
        wait(book.client, book.job)


def test_a_second_load_and_a_chapter_do_not_read_the_book_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    counted = Counted(monkeypatch)
    client, _config = server(tmp_path)
    with client:
        made = make(client, formula_epub(), "book.epub")
        assert made["job"]["state"] == "done", made["job"]
        doc = made["doc"]["id"]
        for _ in range(2):
            assert client.get(f"/documents/{doc}/listen").status_code == 200
        assert client.get(f"/documents/{doc}/listen/chapters/0").status_code == 200
        assert counted.calls == 1


def test_a_command_line_job_draws_formulas_while_its_file_is_unchanged(tmp_path: Path) -> None:
    job, client, source = _outside(tmp_path, formula_epub(), "book.epub")
    page = client.get(f"/documents/{job.id}/listen").text
    assert len(math_boxes(pane_of(page))) == 2
    source.write_bytes(formula_epub() + b"changed")
    page = client.get(f"/documents/{job.id}/listen").text
    assert "math-box" not in page
    assert "a\u2215b = x^2" in page
