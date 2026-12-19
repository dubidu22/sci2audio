"""A Markdown file's TeX formula drawn with KaTeX (#2475, part of #2343).

The server hands the page the TeX of each display formula the record calls a FORMULA, read
from the file again (`extract_markdown_formulas`), in the `data-tex` of an empty, hidden
`.math-box`; the TeX stays shown as today until player.js has drawn it. KaTeX's files are
loaded only by the Listen page of a document that holds such a formula, and the files
shipped are the ones `THIRD_PARTY_LICENSES.md` names, byte for byte.
"""

from __future__ import annotations

import hashlib
import html
import re
from pathlib import Path
from typing import Any

import pytest
from test_web_figures import _outside
from test_web_listen_growing import fragment, start_growing
from test_web_pane_formulas import epub_document, items, pane_of, text_of, view_of
from test_web_player import make, server
from web_helpers import offline, wait  # noqa: F401 - fixture

from sci2audio.core import BlockKind, Document
from sci2audio.extraction import read_markdown
from sci2audio.layout import build_document
from sci2audio.web import figures as figures_module
from sci2audio.web.figures import Formulas, tex_lines

pytestmark = [pytest.mark.timeout(120), pytest.mark.usefixtures("offline")]

ROOT = Path(__file__).resolve().parents[2]
KATEX = ROOT / "src" / "sci2audio" / "web" / "static" / "katex"
LICENCES = ROOT / "THIRD_PARTY_LICENSES.md"
TEX = 'a < b & \\text{"c"}'
MARKDOWN = (
    "# One\n\nText before the formula.\n\n"
    f"$$\n\\frac{{a}}{{b}} = x^2\n$$\n\nText after the formula.\n\n"
    f"$$ {TEX} $$ (2)\n\nText after the second one.\n"
)
SCRIPT = '<script src="/static/katex/katex.min.js" defer></script>'
STYLE = '<link rel="stylesheet" href="/static/katex/katex.min.css">'


def markdown_document(text: str = MARKDOWN) -> Document:
    return build_document(read_markdown(text.encode(), "notes.md"))


def formula_blocks(document: Document) -> list[int]:
    return [n for n, block in enumerate(document.blocks) if block.kind is BlockKind.FORMULA]


def tex_boxes(where: str) -> list[str]:
    """Each formula to be drawn: its box, hidden, with the TeX in `data-tex`."""
    return re.findall(r'<div class="math-box"[^>]*data-tex="[^"]*"[^>]*>', where)


# ---- which lines are asked for and what an item holds --------------------------------------


def test_only_a_markdown_files_formula_blocks_of_one_line_are_asked_for() -> None:
    document = markdown_document()
    first, second = formula_blocks(document)
    assert tex_lines(document) == {
        document.blocks[first].parts[0].item: "\\frac{a}{b} = x^2",
        document.blocks[second].parts[0].item: f"{TEX} (2)",
    }
    assert tex_lines(epub_document()) == {}  # an EPUB's TeX stays text (decision 15)


def test_an_items_tex_is_its_lines_and_the_view_asks_for_katex() -> None:
    document = markdown_document()
    first, second = formula_blocks(document)
    line = document.blocks[first].parts[0].item
    view = view_of(document, tex={line: "\\frac{a}{b}\n= x^2"})
    found = items(view)
    assert found[first].tex == "\\frac{a}{b}\n= x^2"
    assert found[second].tex == ""
    assert found[first].printed == "\\frac{a}{b} = x^2"  # the text found in the file stays
    assert found[first].maths == ""  # never markup: the page draws the TeX itself
    assert view.katex
    plain = view_of(document)
    assert items(plain)[first].tex == ""
    assert not plain.katex


# ---- reading the file again, once -----------------------------------------------------------


class Counted:
    """`extract_markdown_formulas`, counting its calls."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls = 0
        self.real = figures_module.extract_markdown_formulas
        monkeypatch.setattr(figures_module, "extract_markdown_formulas", self)

    def __call__(self, *args: Any) -> dict[str, str] | None:
        self.calls += 1
        return self.real(*args)


def markdown_file(tmp_path: Path, text: str = MARKDOWN) -> tuple[Path, Document]:
    path = tmp_path / "notes.md"
    path.write_bytes(text.encode())
    return path, markdown_document(text)


def test_a_files_tex_is_read_once_and_handed_out_by_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    counted = Counted(monkeypatch)
    path, document = markdown_file(tmp_path)
    first, second = (document.blocks[n].parts[0].item for n in formula_blocks(document))
    formulas = Formulas()
    found = formulas.tex_of("doc", path, document)
    assert found == {first: "\\frac{a}{b} = x^2", second: TEX}
    assert formulas.tex_of("doc", path, document) == found
    assert counted.calls == 1
    assert formulas.of("doc", path, document) == {}  # no MathML is read from Markdown
    assert counted.calls == 1


def test_no_tex_is_handed_out_for_a_changed_or_missing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    counted = Counted(monkeypatch)
    path, document = markdown_file(tmp_path)
    formulas = Formulas()
    path.write_bytes(MARKDOWN.replace("x^2", "x^3").encode())
    assert formulas.tex_of("doc", path, document) == {}
    path.unlink()
    assert formulas.tex_of("doc", path, document) == {}
    assert formulas.tex_of("doc", None, document) == {}
    path.write_bytes(MARKDOWN.encode())
    assert formulas.tex_of("doc", path, document) != {}  # a failed read is not kept
    assert counted.calls == 3


def test_a_file_without_a_formula_block_is_never_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    counted = Counted(monkeypatch)
    path, document = markdown_file(tmp_path, "# One\n\nText with $a = b$ inline.\n")
    assert Formulas().tex_of("doc", path, document) == {}
    assert Formulas().tex_of("doc", path, epub_document()) == {}
    assert counted.calls == 0


def test_any_failure_to_read_gives_no_tex(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: Any) -> None:
        raise RuntimeError("the reader failed")

    monkeypatch.setattr(figures_module, "extract_markdown_formulas", broken)
    path, document = markdown_file(tmp_path)
    assert Formulas().tex_of("doc", path, document) == {}


# ---- the page --------------------------------------------------------------------------------


def test_the_page_hands_the_tex_to_the_script_and_shows_it_as_today(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        made = make(client, MARKDOWN.encode(), "notes.md")
        assert made["job"]["state"] == "done", made["job"]
        page = client.get(f"/documents/{made['doc']['id']}/listen").text
        assert SCRIPT in page
        assert STYLE in page
        assert page.index(SCRIPT) < page.index('<script src="/static/player.js" defer>')
        pane, text = pane_of(page), text_of(page)
        for where in (pane, text):
            first, second = tex_boxes(where)
            assert first == (
                '<div class="math-box" role="group" aria-label="Formula" lang="en"'
                ' data-tex="\\frac{a}{b} = x^2" hidden>'
            )
            assert 'aria-label="Formula 2"' in second
            # escaped in the attribute, and the same TeX once the page reads it
            assert 'data-tex="a &lt; b &amp; \\text{&#34;c&#34;}"' in second
            tex = re.search(r'data-tex="([^"]*)"', second)
            assert tex is not None
            assert html.unescape(tex[1]) == TEX
        # the pane shows the TeX as today, its fold drawn hidden for the script to fill
        assert re.search(
            r'data-tex="[^"]*" hidden><div lang="en" translate="no"></div></div>'
            r'<details hidden><summary lang="en">Text found in the file</summary></details>'
            r'<p class="printed" lang="en">\\frac\{a\}\{b\} = x\^2</p>',
            pane,
        ), pane
        assert "\\frac{a}{b} = x^2</p></details>" in text  # a notice box folds it already
        assert pane.count('class="math-box"') == 2


def test_the_line_ends_of_the_tex_reach_the_page(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        made = make(client, b"# One\n\nText.\n\n$$\na = b % note\n+ c\n$$\n\nMore.\n", "n.md")
        assert made["job"]["state"] == "done", made["job"]
        page = client.get(f"/documents/{made['doc']['id']}/listen").text
        assert 'data-tex="a = b % note\n+ c"' in pane_of(page)


def test_katex_is_loaded_only_for_a_document_with_such_a_formula(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        plain = make(client, b"# One\n\nText with $a = b$ inline.\n", "plain.md")
        page = client.get(f"/documents/{plain['doc']['id']}/listen").text
        assert "/static/player.js" in page
        assert "katex" not in page
        clash = "# One\n\nText.\n\n$$ g = h $$ (2)\n\nText.\n\n$$ g = h (2) $$\n"
        made = make(client, clash.encode(), "clash.md")
        page = client.get(f"/documents/{made['doc']['id']}/listen").text
        assert "katex" not in page
        assert "data-tex" not in page


def test_a_changed_project_file_hands_no_tex_and_the_page_still_opens(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        made = make(client, MARKDOWN.encode(), "notes.md")
        assert made["job"]["state"] == "done", made["job"]
        doc = made["doc"]["id"]
        source = client.app.state.sci2audio.store.get(doc).source
        source.write_bytes(b"# Another file\n")
        page = client.get(f"/documents/{doc}/listen")
        assert page.status_code == 200
        assert "data-tex" not in page.text
        assert "katex" not in page.text
        assert "\\frac{a}{b} = x^2" in page.text  # the text, as before
        source.write_bytes(MARKDOWN.encode())
        assert len(tex_boxes(pane_of(client.get(f"/documents/{doc}/listen").text))) == 2


def test_a_growing_book_loads_katex_at_once_and_its_later_chapter_has_the_tex(
    tmp_path: Path,
) -> None:
    text = (
        "# One\n\nWords.\n\n# Two\n\nMore words.\n\n# Three\n\nIt worked well.\n\n"
        "$$ y = mx + c $$\n"
    )
    book = start_growing(tmp_path, data=text.encode(), name="notes.md")
    try:
        page = book.page()
        assert SCRIPT in page  # its formula lies in a chapter still to come
        assert tex_boxes(page) == []
        book.gate.set()
        wait(book.client, book.job)
        found = fragment(book, 2).json()
        assert len(tex_boxes(found["pane"])) == 1
    finally:
        book.gate.set()
        wait(book.client, book.job)


def test_a_command_line_job_hands_the_tex_while_its_file_is_unchanged(tmp_path: Path) -> None:
    job, client, source = _outside(tmp_path, MARKDOWN.encode(), "notes.md")
    page = client.get(f"/documents/{job.id}/listen").text
    assert len(tex_boxes(pane_of(page))) == 2
    source.write_bytes(MARKDOWN.encode() + b"changed")
    page = client.get(f"/documents/{job.id}/listen").text
    assert "data-tex" not in page
    assert "katex" not in page
    assert "\\frac{a}{b} = x^2" in page


# ---- the files shipped -------------------------------------------------------------------------

KATEX_ROW = re.compile(r"^\| `katex/([A-Za-z0-9_./-]+)` \|.*\| `([0-9a-f]{64})` \|$", re.M)


def test_every_katex_file_matches_its_sha256_in_the_licence_table() -> None:
    table = dict(KATEX_ROW.findall(LICENCES.read_text(encoding="utf-8")))
    shipped = {path.relative_to(KATEX).as_posix() for path in KATEX.rglob("*") if path.is_file()}
    assert len([name for name in shipped if name.endswith(".woff2")]) == 20
    assert {"katex.min.js", "katex.min.css", "LICENSE", "fonts/OFL-katex.txt"} <= shipped
    assert set(table) == shipped
    for name, digest in table.items():
        assert hashlib.sha256((KATEX / name).read_bytes()).hexdigest() == digest, name


def test_the_stylesheet_names_only_fonts_that_ship_or_their_unread_fallbacks() -> None:
    sheet = (KATEX / "katex.min.css").read_text(encoding="utf-8")
    named = set(re.findall(r"url\((fonts/[^)]+)\)", sheet))
    shipped = {f"fonts/{path.name}" for path in (KATEX / "fonts").glob("*.woff2")}
    assert {name for name in named if name.endswith(".woff2")} == shipped
    # a browser asks for .woff or .ttf only if it cannot read woff2
    assert {name.rsplit(".", 1)[1] for name in named - shipped} == {"woff", "ttf"}
    assert len(named - shipped) == 40
