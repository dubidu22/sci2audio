"""The figures pane's items (#2296, spec #2294 decisions 2, 6 and 8).

Each figure, table, formula and code block of a played chapter is one pane item, keyed by
its block index: what its notice box shows today, its name and its caption, also when it is
read as printed. The view also says whether the document holds anything for the pane.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from test_web_figures import _outside, figure_epub, figure_pdf, kinds
from test_web_listen_growing import FIGURED, GATE_TEXT, fragment, start_growing
from test_web_player import make, player_data, readalong, record, server
from web_helpers import offline, wait  # noqa: F401 - fixture

from sci2audio.app.audiobook import Current, Located
from sci2audio.app.playable import ChapterRecord
from sci2audio.core import Block, BlockKind, Document, Section
from sci2audio.extraction import read_epub, read_markdown, read_pdf
from sci2audio.layout import build_document
from sci2audio.testing.documents import make_document
from sci2audio.web.i18n import strings
from sci2audio.web.player import PaneItem, PlayerView, build_view, player_of

pytestmark = [pytest.mark.timeout(120), pytest.mark.usefixtures("offline")]

EN, DE = strings("en"), strings("de")
PRINTED = frozenset({"footnote-texts", "formulas", "tables-and-figures", "code"})


def spoken(document: Document) -> list[tuple[int, int, int]]:
    """One chunk for each block's whole text, furniture left out."""
    return [
        (n, 0, len(block.text))
        for n, block in enumerate(document.blocks)
        if block.kind is not BlockKind.FURNITURE
    ]


def view_of(document: Document, switched_off: frozenset[str] | None = None, **kw: Any) -> Any:
    spans = spoken(document)
    changes: dict[str, Any] = {"chunks": len(spans)}
    if switched_off is not None:
        changes["switched_off"] = switched_off
    return build_view(document, record(**changes), readalong(spans), **kw)


def items(view: PlayerView) -> dict[int, PaneItem]:
    found: dict[int, PaneItem] = {}
    for chapter in view.chapters:
        found.update(chapter.items)
    return found


def placeholders(document: Document) -> list[int]:
    return [n for n, block in enumerate(document.blocks) if block.is_placeholder]


# ---- what each item holds ------------------------------------------------------------------


@pytest.mark.parametrize("switched_off", [None, PRINTED])
def test_a_pdf_figure_holds_its_crop_its_printed_name_and_its_caption(
    switched_off: frozenset[str] | None,
) -> None:
    """Read as its notice or as printed, the item is the same (spec decisions 2, 4, 6)."""
    document = build_document(read_pdf(figure_pdf(), "paper.pdf"))
    (figure,) = kinds(document)[BlockKind.FIGURE]
    found = items(view_of(document, switched_off))
    assert list(found) == [figure]
    item = found[figure]
    assert (item.block, item.kind) == (figure, "figure")
    assert item.name(EN) == item.name(DE) == "Figure 1"  # as printed, in either interface
    assert item.caption == "Figure 1: A chart of things."
    (image,) = item.images
    assert image.region is not None
    assert (image.block, image.n, image.region.page) == (figure, 0, 1)
    assert image.alt == "Figure 1: A chart of things."
    assert item.code == ""


def test_the_notice_box_shows_the_items_own_images() -> None:
    """One crop, the same in the notice box and the item: the text still shows it today."""
    document = build_document(read_pdf(figure_pdf(), "paper.pdf"))
    (figure,) = kinds(document)[BlockKind.FIGURE]
    view = view_of(document)
    (box,) = [b for b in view.chapters[0].blocks if b.index == figure]
    assert box.notice
    assert box.figures == items(view)[figure].images


def test_an_epub_picture_and_table_and_an_unnamed_figure() -> None:
    document = build_document(read_epub(figure_epub(), "book.epub"))
    found = kinds(document)
    named, unnamed = found[BlockKind.FIGURE]
    (table,) = found[BlockKind.TABLE]
    pane = items(view_of(document))
    assert list(pane) == [named, table, unnamed]
    (picture,) = pane[named].images
    assert (picture.ref, picture.region) == ("OEBPS/images/fig.png", None)
    assert pane[named].name(EN) == "Figure 1"
    assert pane[named].caption == "Figure 1: Things."
    # a table keeps its text view: its printed text, no image
    assert pane[table].images == ()
    assert pane[table].printed == "a b"
    assert (pane[table].name(EN), pane[table].name(DE)) == ("Table", "Tabelle")
    assert pane[table].caption == ""
    # no caption names it: the kind's own word, never the notice sentence
    assert (pane[unnamed].name(EN), pane[unnamed].name(DE)) == ("Figure", "Abbildung")
    assert len(pane[unnamed].images) == 1


def test_an_unnamed_picture_skipped_silently_takes_no_notice_words_as_its_alt_text() -> None:
    """#2328: in a notice box a picture without words of its own says the notice (#293);
    skipped silently no word of the notice is on the page, and its name stands by it."""
    document = build_document(read_epub(figure_epub(), "book.epub"))
    _named, unnamed = kinds(document)[BlockKind.FIGURE]
    spans = [span for span in spoken(document) if not document.blocks[span[0]].is_placeholder]
    played = record(chunks=len(spans), skipped_silently=frozenset({"tables-and-figures"}))
    view = build_view(document, played, readalong(spans))
    assert [image.alt for image in items(view)[unnamed].images] == [""]
    assert [image.alt for image in items(view_of(document))[unnamed].images] != [""]


MARKDOWN = b"# One\n\nText here.\n\n$$\nE = mc^2\n$$\n\n```\ndef f():\n    return 1\n```\n\nEnd.\n"


def test_a_markdown_formula_holds_its_tex_and_code_its_indent() -> None:
    document = build_document(read_markdown(MARKDOWN, "notes.md"))
    formula, code = placeholders(document)
    pane = items(view_of(document))
    assert pane[formula].printed == "E = mc^2"
    assert pane[formula].images == ()
    assert (pane[formula].name(EN), pane[formula].name(DE)) == ("Formula", "Formel")
    assert pane[code].code == "def f():\n    return 1"
    assert pane[code].printed == ""
    assert (pane[code].name(EN), pane[code].name(DE)) == ("Code block", "Codeblock")
    printed = items(view_of(document, PRINTED))
    assert printed == pane


def test_a_name_is_the_first_captions_label_as_printed_else_the_formulas_number() -> None:
    document = make_document(
        [
            ("paragraph", "See Fig. 3 and the formula."),
            ("figure", ""),
            Block(BlockKind.CAPTION, "Fig. 3: A chart.", describes=1, label="Fig. 3"),
            Block(BlockKind.CAPTION, "Fig. 4: The same.", describes=1, label="Fig. 4"),
            Block(BlockKind.FORMULA, "x = y (16a)", label="16a"),
            Block(BlockKind.FORMULA, "a = b (2)", label="2"),
            Block(BlockKind.CAPTION, "Equation 2: Balance.", describes=5, label="Equation 2"),
        ]
    )
    pane = items(view_of(document))
    assert pane[1].name(EN) == pane[1].name(DE) == "Fig. 3"  # never read as "Figure 3"
    assert pane[1].caption == "Fig. 3: A chart."
    assert (pane[4].name(EN), pane[4].name(DE)) == ("Formula 16a", "Formel 16a")
    assert pane[5].name(EN) == "Equation 2"  # the caption names it first
    assert pane[4].printed == "x = y (16a)"


def test_every_placeholder_is_an_item_even_one_no_chunk_reads() -> None:
    """Keyed by the block index the show events name (spec decision 9)."""
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "Text."),
            ("table", "a b\n1 2"),
            ("paragraph", "Here x = y holds."),
            ("formula", "x = y"),
            ("code", "print(1)"),
        ]
    )
    data = readalong([(0, 0, 5), (1, 0, 5), (3, 0, 17), (5, 0, 8)])
    view = build_view(document, record(chunks=4), data)
    assert sorted(items(view)) == [2, 4, 5]
    assert sorted(items(view)) == sorted(event.block for event in view.shows)
    assert {n: item.kind for n, item in items(view).items()} == {
        2: "table",
        4: "formula",
        5: "code",
    }


def test_without_figures_an_item_has_no_images() -> None:
    """A command-line job whose file is gone or changed shows no figure (#580)."""
    document = build_document(read_pdf(figure_pdf(), "paper.pdf"))
    (figure,) = kinds(document)[BlockKind.FIGURE]
    item = items(view_of(document, figures=False))[figure]
    assert item.images == ()
    assert (item.name(EN), item.caption) == ("Figure 1", "Figure 1: A chart of things.")


def test_a_command_line_job_without_its_file_has_items_without_images(tmp_path: Path) -> None:
    """#580: the real page of `sci2audio listen` with the file gone."""
    job, client, _source = _outside(tmp_path, figure_pdf(), with_source=False)
    page = client.get(f"/documents/{job.id}/listen")
    assert page.status_code == 200
    view = page.context["view"]
    (item,) = items(view).values()
    assert item.images == ()
    assert item.name(EN) == "Figure 1"
    assert page.context["pane"] is True


# ---- whether the document holds anything for the pane (spec decision 8) ---------------------


def two_chapters(figure_in_second: bool = True) -> Document:
    return make_document(
        [
            ("heading", "One"),
            ("paragraph", "Text."),
            ("heading", "Two"),
            ("figure", "") if figure_in_second else ("paragraph", "More."),
            ("paragraph", "End."),
        ],
        sections=(Section("One", 1, 0, 2), Section("Two", 1, 2, 5)),
    )


def played(document: Document, planned: tuple[int, ...] | None) -> PlayerView:
    """The first chapter played; with `planned`, a book still growing that the job was asked
    to make those chapters of."""
    data = readalong([(0, 0, 3), (1, 0, 5)])
    growing = None if planned is None else ChapterRecord(False, "", planned)
    current = Current(record(chunks=2), Located(Path("/book"), data), growing)
    view, _sentences = player_of(current, document, "digest", "doc", None)
    return view


def test_the_flag_is_false_without_a_placeholder() -> None:
    assert played(two_chapters(figure_in_second=False), (0, 1)).pane is False
    document = make_document([("heading", "One"), ("paragraph", "Text.")])
    assert view_of(document).pane is False


def test_the_flag_is_true_for_a_placeholder_in_a_chapter_still_planned() -> None:
    view = played(two_chapters(), (0, 1))
    assert [c.title for c in view.chapters] == ["One"]
    assert items(view) == {}
    assert view.pane is True


def test_the_flag_is_false_for_a_placeholder_only_in_a_chapter_not_asked_for() -> None:
    assert played(two_chapters(), (0,)).pane is False
    assert played(two_chapters(), None).pane is False  # a finished book of chapter one


def test_the_flag_is_true_for_a_placeholder_in_a_chapter_played() -> None:
    document = build_document(read_pdf(figure_pdf(), "paper.pdf"))
    assert view_of(document).pane is True


def test_the_listen_page_is_given_the_flag(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        with_code = make(client, MARKDOWN, "notes.md")
        plain = make(client, b"# One\n\nJust text here.\n", "plain.md")
        for made, wanted in ((with_code, True), (plain, False)):
            assert made["job"]["state"] == "done", made["job"]
            page = client.get(f"/documents/{made['doc']['id']}/listen")
            assert page.status_code == 200
            assert page.context["pane"] is wanted


# ---- the pane on the Listen page (#2297, spec decisions 5, 6, 24 and 25) ---------------------


def pane_of(page: str) -> str:
    """The figures pane's HTML, which stands after the text and before the side panel."""
    found = re.search(
        r'<section class="figures-pane(?: minimised)?" id="figures".*?</section>', page, re.S
    )
    assert found is not None, "no figures pane"
    return found[0]


def played_name(pane: str, block: int) -> tuple[str, str]:
    """The `lang` attribute of item `block`'s heading and the name on its button (#2298)."""
    found = re.search(
        rf'<h3 class="pane-name"( lang="[^"]+")?><button type="button" class="pane-play"'
        rf' aria-labelledby="pane-name-{block} play-at-{block}"'
        rf' disabled><span id="pane-name-{block}">'
        r"([^<]*)</span>",
        pane,
    )
    assert found is not None, f"no button for item {block}"
    return found[1] or "", found[2]


def test_the_listen_page_draws_the_pane_with_every_item_hidden_until_reached(
    tmp_path: Path,
) -> None:
    client, _config = server(tmp_path)
    with client:
        made = make(client, MARKDOWN, "notes.md")
        assert made["job"]["state"] == "done", made["job"]
        page = client.get(f"/documents/{made['doc']['id']}/listen").text
        pane = pane_of(page)
        # a landmark labelled Figures, after the text and before the side panel, and quiet
        # for screen readers: the voice already announces (spec decision 25)
        assert pane.startswith(
            '<section class="figures-pane" id="figures" aria-labelledby="figures-heading">'
        )
        assert '<h2 id="figures-heading">Figures</h2>' in pane
        assert page.index('id="text"') < page.index('id="figures"') < page.index('id="context"')
        assert "aria-live" not in pane
        assert 'role="status"' not in pane
        assert 'role="alert"' not in pane
        # its list scrolls apart from the text and takes the focus to be scrolled by keys
        assert re.search(
            r'<ol class="pane-list" id="figures-list" aria-labelledby="figures-heading"'
            r' tabindex="0">',
            pane,
        )
        # every item drawn hidden, keyed by the block index the show events name; player.js
        # shows each as the voice reaches it
        data = player_data(page)
        blocks = [int(n) for n in re.findall(r'<li class="pane-item" data-block="(\d+)"', pane)]
        assert blocks == [block for _, _, block, _ in data["shows"]]
        assert len(blocks) == 2
        assert len(re.findall(r'<li class="pane-item" data-block="\d+" hidden>', pane)) == 2
        # its name and what it shows: a formula's TeX as printed, code with its indent; the
        # name is the item's one button (#2298)
        formula, code = blocks
        assert played_name(pane, formula) == ("", "Formula")
        assert played_name(pane, code) == ("", "Code block")
        assert '<p class="printed" lang="en">E = mc^2</p>' in pane
        assert (
            '<pre class="code" translate="no" lang="en"><code>def f():\n    return 1</code></pre>'
            in pane
        )
        client.cookies.set("sci2audio-language", "de")
        german = pane_of(client.get(f"/documents/{made['doc']['id']}/listen").text)
        assert '<h2 id="figures-heading">Abbildungen</h2>' in german
        assert played_name(german, formula) == ("", "Formel")


def test_a_pdf_figures_item_shows_its_crop_its_name_and_its_caption(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        made = make(client, figure_pdf(), "paper.pdf")
        assert made["job"]["state"] == "done", made["job"]
        doc = made["doc"]["id"]
        pane = pane_of(client.get(f"/documents/{doc}/listen").text)
        (block,) = re.findall(r'<li class="pane-item" data-block="(\d+)" hidden>', pane)
        assert played_name(pane, int(block)) == (' lang="en"', "Figure 1")
        # the figure route and alt text of the notice box (#293); its address held back for
        # player.js, which asks for it in or near the pane's view and after the audio, where
        # lazy loading asked for every item a jump showed at once (#2461)
        image = re.search(r'<img class="figure"[^>]*>', pane)
        assert image is not None
        assert f' data-src="/api/v1/documents/{doc}/figures/{block}/0"' in image[0]
        assert " src=" not in image[0]
        assert 'alt="Figure 1: A chart of things."' in image[0]
        assert "loading=" not in image[0]
        # its own width in pixels, so the pane gives it its size before it arrives (#2463)
        assert ' data-pixels="924"' in image[0]
        assert '<p class="pane-caption" lang="en">Figure 1: A chart of things.</p>' in pane


# ---- minimised to a bar and brought back (#2299, spec decisions 8 and 19) ------------------


def area_head(pane: str) -> str:
    """The pane's head: its name and the buttons that fold it to a bar and bring it back."""
    found = re.search(r'<div class="area-head">.*?</div>', pane, re.S)
    assert found is not None, "no head"
    return found[0]


def test_a_document_with_nothing_for_the_pane_draws_it_minimised(tmp_path: Path) -> None:
    """Spec decision 8: a thin bar labelled Figures, whose button brings the pane back."""
    client, _config = server(tmp_path)
    with client:
        made = make(client, b"# One\n\nJust text here.\n", "plain.md")
        assert made["job"]["state"] == "done", made["job"]
        doc = made["doc"]["id"]
        page = client.get(f"/documents/{doc}/listen").text
        assert 'class="listen has-figures"' in page
        pane = pane_of(page)
        assert pane.startswith(
            '<section class="figures-pane minimised" id="figures"'
            ' aria-labelledby="figures-heading">'
        )
        assert '<h2 id="figures-heading">Figures</h2>' in area_head(pane)
        assert "pane-item" not in pane
        assert page.index('id="text"') < page.index('id="figures"') < page.index('id="context"')
        client.cookies.set("sci2audio-language", "de")
        german = pane_of(client.get(f"/documents/{doc}/listen").text)
        assert german.startswith('<section class="figures-pane minimised" id="figures"')
        assert '<h2 id="figures-heading">Abbildungen</h2>' in german


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_pane_has_both_buttons_drawn_disabled_and_the_first_figures_line(
    tmp_path: Path, language: str
) -> None:
    """Minimise and its bar's button, drawn disabled until player.js wires them (#350), each
    named, as icon buttons are; and before the first item one quiet line, never a live
    region (spec decisions 8 and 25)."""
    words = {
        "en": (
            "Minimise the figures pane",
            "Show the figures pane",
            "Figures, tables, formulas and code appear as you listen. "
            "Minimise this pane for more reading space.",
        ),
        "de": (
            "Abbildungsbereich minimieren",
            "Abbildungsbereich zeigen",
            "Abbildungen, Tabellen, Formeln und Code erscheinen beim Hören. "
            "Minimieren Sie den Bereich für mehr Platz zum Lesen.",
        ),
    }[language]
    minimise, restore, first = words
    client, _config = server(tmp_path)
    with client:
        client.cookies.set("sci2audio-language", language)
        made = make(client, MARKDOWN, "notes.md")
        assert made["job"]["state"] == "done", made["job"]
        pane = pane_of(client.get(f"/documents/{made['doc']['id']}/listen").text)
        head = area_head(pane)
        buttons = re.findall(r"<button[^>]*>", head)
        assert buttons == [
            f'<button type="button" class="icon-btn area-minimise" aria-label="{minimise}"'
            f' title="{minimise}" aria-keyshortcuts="G" disabled>',
            f'<button type="button" class="icon-btn area-restore" aria-label="{restore}"'
            f' title="{restore}" aria-keyshortcuts="G" disabled>',
        ]  # the key G does what either does (#2319)
        assert f'<p class="pane-first" id="figures-first">{first}</p>' in pane
        assert pane.index('id="figures-first"') < pane.index('id="figures-list"')
        assert "aria-live" not in pane


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_pane_has_its_handle_drawn_disabled_before_its_head(
    tmp_path: Path, language: str
) -> None:
    """#2301, spec decision 19: a vertical separator between the text and the pane, named
    and pointing at the pane, drawn disabled with no focus until player.js gives it its
    values (#350)."""
    name, folded = {
        "en": ("Resize the figures pane", "Minimised"),
        "de": ("Breite des Abbildungsbereichs ändern", "Minimiert"),
    }[language]
    client, _config = server(tmp_path)
    with client:
        client.cookies.set("sci2audio-language", language)
        made = make(client, MARKDOWN, "notes.md")
        assert made["job"]["state"] == "done", made["job"]
        pane = pane_of(client.get(f"/documents/{made['doc']['id']}/listen").text)
        (handle,) = re.findall(r'<div [^>]*role="separator"[^>]*>', pane)
        assert handle == (
            f'<div class="area-handle" id="figures-handle" role="separator"'
            f' aria-orientation="vertical" aria-controls="figures" aria-label="{name}"'
            f' data-minimised="{folded}" aria-disabled="true">'
        )
        assert pane.index('id="figures-handle"') < pane.index('class="area-head"')


def test_a_growing_book_whose_only_figure_waits_in_a_later_chapter_draws_the_pane(
    tmp_path: Path,
) -> None:
    """Spec decision 8: the formula lies in the third chapter, still being made; the pane is
    shown, with no item yet and its first figure's line."""
    data = (
        b"# Introduction\n\nThings happen.\n\n# Methods\n\nWe measured it.\n\n# Results\n\n"
        + GATE_TEXT.encode()
        + b"\n\n$$\nE = mc^2\n$$\n"
    )
    book = start_growing(tmp_path, data=data, name="paper.md")
    try:
        page = book.page()
        assert len(player_data(page)["chapters"]) == 2
        pane = pane_of(page)
        assert pane.startswith(
            '<section class="figures-pane" id="figures" aria-labelledby="figures-heading">'
        )
        assert "pane-item" not in pane
        assert 'id="figures-first"' in pane
    finally:
        book.gate.set()
        wait(book.client, book.job)


def test_an_older_audiobook_draws_the_pane(tmp_path: Path) -> None:
    """Spec decision 3: an audiobook made before the pane, by a version with no marks."""
    client, config = server(tmp_path)
    with client:
        made = make(client, MARKDOWN, "notes.md")
        doc = made["doc"]["id"]
        path = config.work_root / doc / "audio.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        record["sci2audio"] = "0.9.0"
        path.write_text(json.dumps(record), encoding="utf-8")
        page = client.get(f"/documents/{doc}/listen").text
        assert 'id="marks-note"' in page
        pane = pane_of(page)
        assert len(re.findall(r'<li class="pane-item" data-block="\d+" hidden>', pane)) == 2
        assert len(player_data(page)["shows"]) == 2


# ---- a click on an item plays from its place (#2298, spec decision 5) ----------------------


def items_of(pane: str) -> dict[int, str]:
    """Each item's HTML, by its block."""
    found = re.findall(r'<li class="pane-item" data-block="(\d+)" hidden>(.*?)</li>', pane, re.S)
    return {int(block): html for block, html in found}


def test_each_item_is_one_button_named_by_its_name_and_drawn_disabled(tmp_path: Path) -> None:
    """The item's name and picture are one button, the keyboard's one stop in it, named by
    the name alone; drawn disabled, so a press before player.js ran is never lost (#350)."""
    client, _config = server(tmp_path)
    with client:
        for data, name, count in ((MARKDOWN, "notes.md", 2), (figure_pdf(), "paper.pdf", 1)):
            made = make(client, data, name)
            assert made["job"]["state"] == "done", made["job"]
            pane = pane_of(client.get(f"/documents/{made['doc']['id']}/listen").text)
            found = items_of(pane)
            assert len(found) == count
            for block, html in found.items():
                # the item's own button, then its Enlarge button beside it (#2303) and its
                # Capture button (#2470)
                buttons = re.findall(r"<button[^>]*>", html)
                assert len(buttons) == 3, html
                assert buttons[0] == (
                    f'<button type="button" class="pane-play" aria-labelledby="pane-name-{block} '
                    f'play-at-{block}" disabled>'
                ), html
                assert 'class="icon-btn pane-enlarge"' in buttons[1], html
                assert 'class="icon-btn pane-capture"' in buttons[2], html
                assert "tabindex" not in html
                inside = html.split("<button", 1)[1].split("</button>", 1)[0]
                # the picture is part of the button; the code, the printed text and the
                # caption stay outside it, to be read and selected
                assert len(re.findall(r'<img class="figure"', inside)) == len(
                    re.findall(r'<img class="figure"', html)
                )
                assert "<pre" not in inside
                assert 'class="printed"' not in inside
                assert 'class="pane-caption"' not in inside
            if name == "paper.pdf":
                (html,) = found.values()
                assert '<img class="figure"' in html.split("</button>")[0]


# ---- an item can be enlarged over the window (#2303, spec decision 5) ---------------------


@pytest.mark.parametrize(
    ("language", "named"),
    [
        ("en", ("Enlarge Formula", "Enlarge Code block", "Enlarge")),
        ("de", ("Formel vergrößern", "Codeblock vergrößern", "Vergrößern")),
    ],
)
def test_each_item_has_an_enlarge_button_beside_its_own_named_after_it(
    tmp_path: Path, language: str, named: tuple[str, str, str]
) -> None:
    """After the item's heading, never inside its button; an icon button named after the
    item, drawn disabled until player.js runs (#350)."""
    client, _config = server(tmp_path)
    with client:
        client.cookies.set("sci2audio-language", language)
        made = make(client, MARKDOWN, "notes.md")
        assert made["job"]["state"] == "done", made["job"]
        found = items_of(pane_of(client.get(f"/documents/{made['doc']['id']}/listen").text))
        assert len(found) == 2
        for (block, html), name in zip(found.items(), named[:2], strict=True):
            heading, after = html.split("</h3>", 1)
            assert "pane-enlarge" not in heading
            assert after.lstrip().startswith(
                f'<button type="button" class="icon-btn pane-enlarge" data-block="{block}"'
                f' aria-label="{name}" title="{named[2]}" disabled>'
                '<svg class="i s" aria-hidden="true" focusable="false">'
                f'<use href="#i-enlarge"></use></svg>{named[2]}</button>'
            ), after


def test_the_listen_page_draws_one_empty_dialog_for_an_enlarged_item(tmp_path: Path) -> None:
    """One modal dialog, named by its heading, which player.js fills with the item enlarged;
    its Close button drawn disabled until player.js runs (#350). Its body takes the focus, so
    the keys scroll it."""
    client, _config = server(tmp_path)
    with client:
        made = make(client, MARKDOWN, "notes.md")
        page = client.get(f"/documents/{made['doc']['id']}/listen").text
        assert page.count("<dialog") == 2  # the keyboard shortcuts sheet's and this
        found = re.search(r'<dialog id="enlarged".*?</dialog>', page, re.S)
        assert found is not None
        sheet = found[0]
        assert sheet.startswith(
            '<dialog id="enlarged" class="enlarged-sheet" aria-labelledby="enlarged-title">'
        )
        assert '<h2 id="enlarged-title"></h2>' in sheet
        assert re.search(
            r'<button type="button" class="icon-btn" id="enlarged-close" aria-label="Close"'
            r' title="Close" disabled>',
            sheet,
        )
        assert (
            '<div class="enlarged-body" id="enlarged-body" tabindex="0" autofocus></div>' in sheet
        )
        # the page keeps it outside the view's grid, after the side panel
        assert page.index('id="context"') < page.index('id="enlarged"')


# ---- while the pane shows, an item leaves the text (#2300, spec decision 7) ----------------


def notice_boxes(html: str) -> dict[int, str]:
    """Each notice box in the text, by its first chunk: its whole HTML, up to its own closing
    tag on a line of its own, so a drawn formula's box inside it does not end it (#2475)."""
    box = r'(<div class="block notice s[^"]*"[^>]*data-chunk="(\d+)">.*?\n</div>)'
    found = re.findall(box, html, re.S)
    return {int(chunk): box for box, chunk in found}


@pytest.mark.parametrize(("language", "said"), [("en", "Shown beside"), ("de", "Daneben gezeigt")])
def test_a_notice_box_with_a_pane_item_has_a_shown_beside_button_after_its_words(
    tmp_path: Path, language: str, said: str
) -> None:
    """The button follows the words, outside the `p > span` Focus listening copies, named
    after the item by its own words and the item's name in the pane; drawn disabled until
    player.js runs (#350). The box keeps all it shows, for the pane minimised."""
    client, _config = server(tmp_path)
    with client:
        client.cookies.set("sci2audio-language", language)
        made = make(client, MARKDOWN, "notes.md")
        assert made["job"]["state"] == "done", made["job"]
        page = client.get(f"/documents/{made['doc']['id']}/listen").text
        text = page.split('id="text"', 1)[1].split('id="figures"', 1)[0]
        boxes = list(notice_boxes(text).values())
        blocks = [block for _, _, block, _ in player_data(page)["shows"]]
        assert len(boxes) == len(blocks) == 2
        for box, block in zip(boxes, blocks, strict=True):
            assert box.startswith('<div class="block notice s beside"'), box
            button = (
                f'<button type="button" class="sm shown-beside" id="beside-{block}"'
                f' data-block="{block}" aria-labelledby="beside-{block} pane-name-{block}"'
                f' lang="{language}" disabled>{said}</button>'  # the interface's word (#2460)
            )
            assert button in box, box
            assert box.index("</p>") < box.index(button)  # after the words, outside the <p>
        formula, code = boxes
        # the TeX as printed, for the pane minimised; the summary in the interface's language
        assert f'<details><summary lang="{language}">' in formula
        assert '<pre class="code" translate="no">' in code
        # the name is the pane item's own, which the button's name takes
        assert f'<span id="pane-name-{blocks[0]}">' in pane_of(page)


def test_a_block_read_as_printed_stays_in_the_text_with_no_button(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        made = make(client, MARKDOWN, "notes.md", switched_off=["formulas", "code"])
        assert made["job"]["state"] == "done", made["job"]
        page = client.get(f"/documents/{made['doc']['id']}/listen").text
        assert "shown-beside" not in page
        assert 'class="block notice' not in page
        assert len(items_of(pane_of(page))) == 2  # the pane still shows both (decision 4)


def test_a_chapter_that_arrives_draws_its_notices_as_the_page_does(tmp_path: Path) -> None:
    """Spec decision 7: a chapter that arrives in a growing book brings its pane items
    (#2304), so its notice boxes are drawn as the page draws its own: what they show leaves
    the text while the pane is visible, and a Shown beside button follows the words."""
    book = start_growing(tmp_path, data=FIGURED, name="paper.md")
    try:
        page = book.page()
        on_page = notice_boxes(page)
        assert len(on_page) == 2
        assert all("shown-beside" in box for box in on_page.values())
        for n in range(2):
            html = fragment(book, n).json()["html"]
            boxes = notice_boxes(html)
            assert len(boxes) == 1
            ((chunk, box),) = boxes.items()
            assert box == on_page[chunk]
            assert box.startswith('<div class="block notice s beside"'), box
            assert "<details>" in box or '<pre class="code"' in box
    finally:
        book.gate.set()
        wait(book.client, book.job)


def test_a_growing_book_draws_its_silent_items_on_the_page_and_in_a_chapter_that_arrives(
    tmp_path: Path,
) -> None:
    """#2328: while the audiobook is made, the page reads the kinds skipped silently off the
    web's note (#724); a chapter that arrives draws its items as the page does (#2304)."""
    silent = ["tables-and-figures", "code"]
    book = start_growing(tmp_path, data=FIGURED, name="paper.md", skipped_silently=silent)
    try:
        page = book.page()
        shows = player_data(page)["shows"]
        assert len(shows) == 2
        assert notice_boxes(page) == {}
        for n, (_, _, block, _) in enumerate(shows):
            found = fragment(book, n).json()
            assert found["shows"] == [shows[n]]
            assert found["silent"] == [block]  # its cue comes with it (#2340)
            start = f'<div class="block notice silent beside" data-block="{block}">'
            (box,) = re.findall(re.escape(start) + ".*?</div>", found["html"], re.S)
            assert box in page
            assert "shown-beside" in box
            assert "Spoken notice" not in found["html"]
    finally:
        book.gate.set()
        wait(book.client, book.job)
