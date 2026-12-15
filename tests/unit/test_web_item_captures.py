"""A figures pane item captured as Note, Quote, Card or Mark (#2470, #2342): the page's data
names the sentence each item's capture stands at, and the capture route takes an item in
place of a chunk, working out the same sentence on the server. The capture is an ordinary
one: placed, listed, exported and found again like any other."""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from pdf_maker import Text, make_pdf
from test_web_captures_api import file_of, page_data
from test_web_figures import CHART
from test_web_player import make, readalong, record, work_of
from web_helpers import FakeClock, events, make_config, offline, program  # noqa: F401 - fixture

from sci2audio.app.captures import CAPTURES
from sci2audio.core import Block, BlockKind, Section
from sci2audio.testing.documents import make_document
from sci2audio.web import create_app
from sci2audio.web.player import build_view, chapter_data

pytestmark = [pytest.mark.timeout(120), pytest.mark.usefixtures("offline")]

CAPTION = "Fig. 1. A chart of things. It has bars."
MARKDOWN = b"# One\n\nText here.\n\n$$\nE = mc^2\n$$\n\nEnd of it.\n"


def figure_paper(caption: str = CAPTION) -> bytes:
    return make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("Things happen and the chart below shows them.", 72, 100, size=11),
            CHART,
            Text(caption, 100, 370, size=9),
            Text("More text follows the figure here.", 72, 420, size=11),
        ]
    )


@pytest.fixture
def paper(tmp_path: Path) -> dict[str, Any]:
    """A PDF whose figure's caption opens with "Fig. 1.", and a Markdown file with a formula."""
    voice = FakeVoice()
    config = make_config(tmp_path)
    app = create_app(config, voice=lambda models_dir: voice.source(), clock=FakeClock())
    client = program(app, config)
    doc = make(client, figure_paper(), "paper.pdf")["doc"]["id"]
    data = page_data(client, doc)
    return {"client": client, "config": config, "doc": doc, "data": data}


def post(client: Any, doc: str, body: dict[str, Any], status: int = 201) -> Any:
    answer = client.post(f"/api/v1/documents/{doc}/captures", json=body)
    assert answer.status_code == status, answer.text
    return answer.json()


def item_of(data: dict[str, Any]) -> list[Any]:
    (row,) = data["items"]
    return list(row)


# ---- the page's data ----------------------------------------------------------------------


def test_the_page_names_each_items_sentence_its_first_chunk_and_text(
    paper: dict[str, Any],
) -> None:
    data = paper["data"]
    _, chunk, opens, text = item_of(data)
    assert text == "Fig. 1. A chart of things."
    # the label's sentence opens it; the capture shows at the longer one, its own sentence
    assert data["sentences"][chunk] == chunk
    assert data["sentences"][opens] == opens
    assert opens < chunk
    shown = [n for n, c in enumerate(data["chunks"]) if c[3]]
    assert opens in shown
    assert chunk in shown


def test_an_item_without_a_sentence_has_no_row() -> None:
    document = make_document(
        [("heading", "One"), ("paragraph", "Before."), ("figure", ""), ("formula", "a = b")]
    )
    spans = [(0, 0, 3), (1, 0, 7), (3, 0, 5)]
    view = build_view(document, record(chunks=len(spans)), readalong(spans))
    assert view.data("d")["items"] == [[3, 2, 2, "a = b"]]
    (chapter,) = view.chapters
    assert chapter.items[2].capturable is None
    assert chapter.items[3].capturable is not None


def test_a_chapter_holds_the_rows_of_its_items_and_of_an_earlier_item_captioned_in_it() -> None:
    blocks = [
        Block(BlockKind.HEADING, "One"),
        Block(BlockKind.PARAGRAPH, "Before it."),
        Block(BlockKind.FIGURE, ""),
        Block(BlockKind.HEADING, "Two"),
        Block(BlockKind.CAPTION, "Figure 1: Its words.", describes=2, label="Figure 1"),
        Block(BlockKind.PARAGRAPH, "After it."),
        Block(BlockKind.FORMULA, "x = 1"),
    ]
    sections = (Section("One", 1, 0, 3), Section("Two", 1, 3, 7))
    document = make_document(blocks, sections=sections)
    spans = [(0, 0, 3), (1, 0, 10), (3, 0, 3), (4, 0, 20), (5, 0, 9), (6, 0, 5)]
    data = readalong(spans, chapters=(("One", 0), ("Two", 2)), chapter_of=[0, 0, 1, 1, 1, 1])
    view = build_view(document, record(chunks=len(spans)), data)
    rows = view.data("d")["items"]
    assert rows == [[2, 3, 3, "Figure 1: Its words."], [6, 5, 5, "x = 1"]]
    # the figure stands in chapter one, its caption is read in chapter two: both send it
    assert chapter_data(view, 0)["items"] == [[2, 3, 3, "Figure 1: Its words."]]
    assert chapter_data(view, 1)["items"] == rows


def test_the_text_is_as_the_sheet_shows_it() -> None:
    caption = Block(BlockKind.CAPTION, "Figure 1: A chart\nof things, im-\nportant.", describes=0)
    document = make_document([Block(BlockKind.FIGURE, ""), caption])
    spans = [(1, 0, len(caption.text))]
    view = build_view(document, record(chunks=1), readalong(spans))
    (chapter,) = view.chapters
    (drawn,) = [b for b in chapter.blocks if b.index == 1]
    sheet = "".join(piece.text for piece in drawn.pieces).strip()
    assert sheet == "Figure 1: A chart of things, important."  # the hyphen joined, as read
    assert view.data("d")["items"] == [[0, 0, 0, sheet]]


# ---- capturing an item ------------------------------------------------------------------


def test_an_item_is_captured_at_the_sentence_the_page_names(paper: dict[str, Any]) -> None:
    client, doc, data = paper["client"], paper["doc"], paper["data"]
    block, chunk, _, text = item_of(data)
    stamp = data["audiobook"]
    quote = post(client, doc, {"type": "quote", "item": block, "audiobook": stamp})
    assert (quote["chunk"], quote["state"], quote["sentence"]) == (chunk, "found", text)
    saved = file_of(work_of(paper["config"], doc))
    assert saved["version"] == 1
    (stored,) = saved["captures"]
    assert stored["anchor"]["text"] == text
    assert stored["type"] == "quote"
    # the page shows it at the same sentence
    (shown,) = page_data(client, doc)["captures"]
    assert (shown["id"], shown["chunk"]) == (quote["id"], chunk)
    # a second quote answers the first; a second note is refused, its text never lost
    again = post(client, doc, {"type": "quote", "item": block, "audiobook": stamp}, 200)
    assert again["id"] == quote["id"]
    note = {"type": "note", "item": block, "audiobook": stamp, "text": "Mine."}
    post(client, doc, note)
    refused = post(client, doc, {**note, "text": "Other."}, 409)
    assert refused["error"] == "note-exists"
    # the key on the item's sentence holds the same capture
    by_chunk = post(client, doc, {"type": "quote", "chunk": chunk, "audiobook": stamp}, 200)
    assert by_chunk["id"] == quote["id"]


def test_a_card_on_an_item_has_its_sentence_as_front(paper: dict[str, Any]) -> None:
    client, doc, data = paper["client"], paper["doc"], paper["data"]
    block, _, _, text = item_of(data)
    body = {"type": "card", "item": block, "audiobook": data["audiobook"], "text": "Back."}
    card = post(client, doc, body)
    assert (card["sentence"], card["text"]) == (text, "Back.")
    assert file_of(work_of(paper["config"], doc))["version"] == 2


@pytest.mark.parametrize(
    "body",
    [
        {"type": "quote"},  # neither chunk nor item
        {"type": "quote", "chunk": 1, "item": 2},  # both
        {"type": "quote", "item": "2"},  # not a number
        {"type": "quote", "item": -1},
    ],
    ids=["neither", "both", "text", "negative"],
)
def test_neither_or_both_of_chunk_and_item_is_refused(
    paper: dict[str, Any], body: dict[str, Any]
) -> None:
    client, doc, data = paper["client"], paper["doc"], paper["data"]
    post(client, doc, {"type": "mark", "chunk": item_of(data)[1], "audiobook": data["audiobook"]})
    work = work_of(paper["config"], doc)
    before = (work / CAPTURES).read_bytes()
    refused = post(client, doc, {**body, "audiobook": data["audiobook"]}, 422)
    assert refused["error"] == "invalid"
    assert (work / CAPTURES).read_bytes() == before


def test_a_block_that_is_no_item_or_has_no_sentence_is_refused(paper: dict[str, Any]) -> None:
    client, doc, data = paper["client"], paper["doc"], paper["data"]
    block = item_of(data)[0]
    stamp = data["audiobook"]
    for other in (0, block + 1, 10_000):  # a heading, the caption, no block at all
        refused = post(client, doc, {"type": "quote", "item": other, "audiobook": stamp}, 422)
        assert refused["error"] == "no-such-item"
    assert not (work_of(paper["config"], doc) / CAPTURES).exists()


def test_a_picture_with_neither_text_nor_caption_is_refused(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    app = create_app(config, voice=lambda models_dir: FakeVoice().source(), clock=FakeClock())
    client = program(app, config)
    pdf = make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("Things happen and the chart below shows them.", 72, 100, size=11),
            CHART,
            Text("More text follows the figure here.", 72, 420, size=11),
        ]
    )
    doc = make(client, pdf, "bare.pdf")["doc"]["id"]
    data = page_data(client, doc)
    assert data["items"] == []
    page = client.get(f"/documents/{doc}/listen").text
    assert "pane-capture" not in page
    figure = json.loads(json.dumps(data["shows"]))[0][2]
    refused = post(
        client, doc, {"type": "mark", "item": figure, "audiobook": data["audiobook"]}, 422
    )
    assert refused["error"] == "no-such-item"


def test_a_page_of_an_older_audiobook_is_refused(paper: dict[str, Any]) -> None:
    client, doc, data = paper["client"], paper["doc"], paper["data"]
    body = {"type": "quote", "item": item_of(data)[0], "audiobook": "0" * 16}
    assert post(client, doc, body, 409)["error"] == "other-audiobook"


# ---- found again after a Regenerate, and exported -------------------------------------------


def remake(client: Any, doc: str, **settings: Any) -> None:
    body = {"kind": "audio", "document": doc, "settings": settings, "overwrite": True}
    job = client.post("/api/v1/jobs", json=body).json()
    final = json.loads(events(client, job["id"])[-1][1])
    assert final["state"] == "done", final.get("error")


@pytest.mark.parametrize("silent", [False, True], ids=["notices", "silent"])
def test_a_figures_quote_is_found_at_its_caption_in_an_audiobook_made_again(
    paper: dict[str, Any], silent: bool
) -> None:
    client, doc, data = paper["client"], paper["doc"], paper["data"]
    block, _, _, text = item_of(data)
    post(client, doc, {"type": "quote", "item": block, "audiobook": data["audiobook"]})
    settings = {"skipped_silently": ["tables-and-figures"]} if silent else {"speed": 1.1}
    remake(client, doc, **settings)
    again = page_data(client, doc)
    assert again["audiobook"] != data["audiobook"]
    (quote,) = again["captures"]
    assert (quote["state"], quote["sentence"]) == ("found", text)
    assert quote["chunk"] == item_of(again)[1]


def test_a_formulas_quote_is_not_read_once_formulas_are_skipped_and_stays_removable(
    tmp_path: Path,
) -> None:
    config = make_config(tmp_path)
    app = create_app(config, voice=lambda models_dir: FakeVoice().source(), clock=FakeClock())
    client = program(app, config)
    doc = make(client, MARKDOWN, "notes.md")["doc"]["id"]
    data = page_data(client, doc)
    block = item_of(data)[0]
    quote = post(client, doc, {"type": "quote", "item": block, "audiobook": data["audiobook"]})
    assert quote["sentence"] == "E = mc^2"
    remake(client, doc, skipped_silently=["formulas"])
    (listed,) = page_data(client, doc)["captures"]
    assert (listed["id"], listed["state"], listed["chunk"]) == (quote["id"], "not-read", None)
    url = f"/api/v1/documents/{doc}/captures/{quote['id']}"
    assert client.delete(url).status_code == 200
    assert page_data(client, doc)["captures"] == []
    assert client.post(f"{url}/restore").status_code == 201
    (back,) = page_data(client, doc)["captures"]
    assert (back["id"], back["state"]) == (quote["id"], "not-read")


def test_the_exports_hold_a_figures_quote_and_card_with_label_sentence_and_page(
    paper: dict[str, Any], tmp_path: Path
) -> None:
    client, doc, data = paper["client"], paper["doc"], paper["data"]
    block, _, _, text = item_of(data)
    stamp = data["audiobook"]
    post(client, doc, {"type": "quote", "item": block, "audiobook": stamp})
    post(client, doc, {"type": "card", "item": block, "audiobook": stamp, "text": "Bars."})
    folder = tmp_path / "exports"
    folder.mkdir()
    for form in ("md", "ris", "csv", "anki"):
        body = {"format": form, "folder": str(folder), "document": doc}
        answer = client.post("/api/v1/captures/export", json=body)
        assert answer.status_code == 201, answer.text
    markdown = (folder / "paper.pdf.md").read_text(encoding="utf-8")
    assert f"## Quote · p. 1\n\n> {text}\n" in markdown
    ris = (folder / "paper.pdf.ris").read_bytes().decode("utf-8")
    assert f"N1  - Quote · p. 1\r\n {text}\r\n" in ris
    data_rows = (folder / "paper.pdf.csv").read_bytes().decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(data_rows, newline="")))
    assert ["paper.pdf", "quote", "1", text, ""] in rows
    anki = (folder / "paper.pdf-anki.txt").read_text(encoding="utf-8")
    assert f"{text}\tBars.\tsci2audio paper.pdf\n" in anki


# ---- the Capture button and its menu, as drawn ----------------------------------------------


@pytest.mark.parametrize(
    ("language", "name", "words", "edits"),
    [
        (
            "en",
            "Capture Fig. 1",
            ("Capture", "Note", "Quote", "Card", "Mark"),
            ("Edit note", "Edit card"),
        ),
        (
            "de",
            "Fig. 1 festhalten",
            ("Festhalten", "Notiz", "Zitat", "Karte", "Marke"),
            ("Notiz bearbeiten", "Karte bearbeiten"),
        ),
    ],
)
def test_an_item_has_a_capture_button_after_enlarge_and_the_page_one_menu(
    paper: dict[str, Any], language: str, name: str, words: tuple[str, ...], edits: tuple[str, str]
) -> None:
    client, doc = paper["client"], paper["doc"]
    client.cookies.set("sci2audio-language", language)
    page = client.get(f"/documents/{doc}/listen").text
    block = item_of(paper["data"])[0]
    item = page[page.index(f'<li class="pane-item" data-block="{block}"') :]
    item = item[: item.index("</li>")]
    after = item[item.index("pane-enlarge") :]
    button = re.search(r'<button type="button" class="icon-btn pane-capture"[^>]*>', after)
    assert button is not None, item
    assert button[0] == (
        f'<button type="button" class="icon-btn pane-capture" data-block="{block}"'
        ' aria-haspopup="menu" aria-expanded="false" aria-controls="item-capture-menu"'
        f' aria-label="{name}" title="{words[0]}" disabled>'
    )
    # one menu, outside the list, hidden, named Capture; its entries in the dock's order
    menu = page[page.index('<ul class="view-list item-menu"') :]
    menu = menu[: menu.index("</ul>")]
    assert page.index("</ol>", page.index('id="figures-list"')) < page.index(
        'id="item-capture-menu"'
    )
    assert f'role="menu" aria-label="{words[0]}" hidden>' in menu
    entries = re.findall(r'<button type="button" role="(\w+)" data-kind="(\w+)"[^>]*>', menu)
    assert entries == [
        ("menuitem", "note"),
        ("menuitemcheckbox", "quote"),
        ("menuitem", "card"),
        ("menuitemcheckbox", "mark"),
    ]
    labels = re.findall(r'<span class="view-label"[^>]*>([^<]*)</span>', menu)
    assert tuple(labels) == words[1:]
    assert f'data-edit="{edits[0]}"' in menu
    assert f'data-edit="{edits[1]}"' in menu
    assert menu.count('aria-checked="false"') == 2
    assert [k for k in re.findall(r'aria-keyshortcuts="(\w)"', menu)] == ["N", "Q", "C", "M"]
    assert menu.count(" disabled>") == 4
