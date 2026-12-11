"""The footnote strip's items (#2309, spec #2294 decisions 3, 10, 13, 24 and 25).

Below the text a strip shows the footnote of the sentence being read. The server draws one
item per note the audiobook reads, hidden, with the text's own `parts`, its sentences
marked by `data-element` instead of ids; each chapter holds the items whose event lies in
it, so the chapter route brings a growing book's notes. player.js picks the group to show.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from test_web_listen_growing import GATE_TEXT, fragment, start_growing
from test_web_player import (
    make,
    note,
    player_data,
    readalong,
    record,
    server,
    two_notes,
)
from web_helpers import offline, wait  # noqa: F401 - fixture

from sci2audio.core import Block, BlockKind, Section
from sci2audio.testing.documents import make_document
from sci2audio.web.player import PlayerView, build_view

pytestmark = [pytest.mark.timeout(120), pytest.mark.usefixtures("offline")]

# three notes: one after "It works.", two after "It holds."
NOTED = (
    b"# Paper\n\nIt works.[^a] It holds.[^b][^c] Done.\n\n[^a]: A short note.\n\n"
    b"[^b]: Second note. With two sentences.\n\n[^c]: Third.\n"
)


def strip_blocks(view: PlayerView) -> list[list[int]]:
    """Each chapter's strip items, by the note's block."""
    return [[item.note.block for item in chapter.strip] for chapter in view.chapters]


# ---- which notes each chapter draws ----------------------------------------------------------


def test_every_note_the_audiobook_reads_is_an_item_of_its_chapter_in_time_order() -> None:
    """Spec decision 10: by default every note is read in full and shown in the strip."""
    spans = [(0, 0, 3), (0, 3, 9), (1, 0, 1), (1, 2, 9), (0, 11, 20), (2, 0, 1), (2, 2, 10)]
    view = build_view(two_notes(), record(chunks=8), readalong([*spans, (0, 22, 27)], joins=[1]))
    assert strip_blocks(view) == [[1, 2]]
    first, second = view.chapters[0].strip
    assert first.note.show.chunk == 0
    assert second.note.show.chunk == 4
    # the note as the text draws it: the same block view, its sentences and their marks
    assert first.block.index == 1
    elements = [piece.element for piece in first.block.pieces if piece.element]
    assert elements == list(dict.fromkeys(view.chunks[n][3] for n in (2, 3)))


def test_a_note_belongs_to_the_chapter_its_event_lies_in() -> None:
    """The chapter route hands out a chapter's items with its chunks: a note read at the end
    of chapter one, though printed in chapter two, is chapter one's."""
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "It works. It holds.1"),
            ("heading", "2 Two"),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
            ("paragraph", "More.2"),
            Block(BlockKind.FOOTNOTE, "2 Another.", label="2"),
        ],
        sections=[Section("1 One", 1, 0, 2), Section("2 Two", 1, 2, 6)],
        tags={1: [(19, 20, "sup")], 4: [(5, 6, "sup")]},
    )
    spans = [(0, 0, 5), (1, 0, 9), (1, 10, 19), (3, 0, 1), (3, 2, 9), (2, 0, 5), (4, 0, 5)]
    spans += [(5, 0, 1), (5, 2, 10)]
    data = readalong(spans, (("One", 0), ("Two", 5)), [0, 0, 0, 0, 0, 1, 1, 1, 1])
    view = build_view(document, record(chunks=9), data)
    assert strip_blocks(view) == [[3], [5]]


def test_a_note_left_out_on_prepare_has_no_item_until_2313() -> None:
    """Notes left out on the Prepare page show in the strip with #2313; until then the
    strip draws only the notes the voice reads."""
    spans = [(0, 0, 9), (0, 11, 20), (0, 22, 27)]
    view = build_view(two_notes(), record(chunks=3, switched_off=frozenset()), readalong(spans))
    assert [n["left_out"] for n in view.data("doc")["notes"]] == [True, True]
    assert strip_blocks(view) == [[]]


def test_an_audiobook_read_before_213_has_an_item_for_each_note_where_it_is_heard() -> None:
    """Spec decision 3: the notes were read where printed, after "More."."""
    document = make_document(
        [
            ("paragraph", "It works.1 It holds.2 Done."),
            ("paragraph", "More."),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
            Block(BlockKind.FOOTNOTE, "2 Another.", label="2"),
        ],
        tags={0: [(9, 10, "sup"), (20, 21, "sup")]},
    )
    spans = [(0, 0, 9), (0, 11, 20), (0, 22, 27), (1, 0, 5)]
    spans += [(2, 0, 1), (2, 2, 9), (3, 0, 1), (3, 2, 10)]
    view = build_view(document, record(chunks=8), readalong(spans))
    assert view.data("doc")["notes"] == [
        note(2, (4.0, 4), hint=4, text=(5, 5)),
        note(3, (6.0, 6), hint=6, text=(7, 7), mark="2"),
    ]
    assert strip_blocks(view) == [[2, 3]]


# ---- the strip on the Listen page ------------------------------------------------------------


def strip_of(page: str) -> str:
    """The footnote strip's HTML, which stands after the text, at the foot of its column."""
    found = re.search(r'<section class="footnote-strip" id="footnotes".*?</section>', page, re.S)
    assert found is not None, "no footnote strip"
    return found[0]


def items_of(strip: str) -> dict[int, str]:
    """Each item's HTML, by its note's block."""
    found = re.findall(r'<li class="strip-item" data-block="(\d+)" hidden>(.*?)</li>', strip, re.S)
    return {int(block): html for block, html in found}


def words(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html)).strip()


def test_the_listen_page_draws_the_strip_with_every_note_hidden_until_reached(
    tmp_path: Path,
) -> None:
    client, _config = server(tmp_path)
    with client:
        made = make(client, NOTED, "notes.md")
        assert made["job"]["state"] == "done", made["job"]
        page = client.get(f"/documents/{made['doc']['id']}/listen").text
        strip = strip_of(page)
        # a region labelled Footnotes at the foot of the text column, after the text and
        # before the side panel, quiet for screen readers: the voice already reads the note
        # (spec decision 25)
        assert strip.startswith(
            '<section class="footnote-strip" id="footnotes" aria-labelledby="footnotes-heading">'
        )
        assert '<h2 id="footnotes-heading">Footnotes</h2>' in strip
        assert page.index('id="text"') < page.index('id="footnotes"') < page.index('id="context"')
        assert page.index('id="footnotes"') < page.index('id="focus-view"')
        for loud in ("aria-live", 'role="status"', 'role="alert"', 'role="log"'):
            assert loud not in strip
        # one quiet line before the first note
        quiet = "Footnotes appear here as they are read."
        assert f'<p class="strip-first" id="footnotes-first">{quiet}</p>' in strip
        # its list scrolls apart from the text and takes the focus to be scrolled by keys
        assert re.search(
            r'<ol class="strip-list" id="footnotes-list" aria-labelledby="footnotes-heading"'
            r' tabindex="0">',
            strip,
        )
        # every note drawn hidden, keyed by its block, in the order of the data's notes
        data = player_data(page)
        assert list(items_of(strip)) == [note["block"] for note in data["notes"]]
        assert len(data["notes"]) == 3
        client.cookies.set("sci2audio-language", "de")
        german = strip_of(client.get(f"/documents/{made['doc']['id']}/listen").text)
        assert '<h2 id="footnotes-heading">Fußnoten</h2>' in german
        assert "Fußnoten erscheinen hier, sobald sie gelesen werden." in german


def test_each_item_draws_its_note_as_the_text_does_with_no_ids(tmp_path: Path) -> None:
    """The item holds the note's own words, in the document's language, its sentences
    marked by `data-element`, the ids of the text's sentences, so no id is drawn twice."""
    client, _config = server(tmp_path)
    with client:
        made = make(client, NOTED, "notes.md")
        page = client.get(f"/documents/{made['doc']['id']}/listen").text
        strip = strip_of(page)
        data = player_data(page)
        found = items_of(strip)
        assert [words(html) for html in found.values()] == [
            "A short note.",
            "Second note. With two sentences.",
            "Third.",
        ]
        ids = re.findall(r'\sid="([^"]+)"', page)
        assert len(ids) == len(set(ids)), "an id drawn twice"
        for record_ in data["notes"]:
            html = found[record_["block"]]
            assert " id=" not in html
            assert '<p class="strip-note" lang="en">' in html
            elements = re.findall(r'<span class="strip-s" data-element="([^"]+)">', html)
            chunks = range(record_["first"], record_["last"] + 1)
            assert elements == list(dict.fromkeys(data["chunks"][n][3] for n in chunks))
            for element in elements:
                assert f'id="{element}"' in page.split('id="footnotes"')[0]


def test_a_document_without_notes_draws_the_strip_with_its_quiet_line_only(
    tmp_path: Path,
) -> None:
    """Until #2310 minimises it, the strip is always there."""
    client, _config = server(tmp_path)
    with client:
        made = make(client, b"# One\n\nJust text here.\n", "plain.md")
        assert made["job"]["state"] == "done", made["job"]
        strip = strip_of(client.get(f"/documents/{made['doc']['id']}/listen").text)
        assert 'id="footnotes-first"' in strip
        assert items_of(strip) == {}


def test_an_older_audiobook_draws_the_strip(tmp_path: Path) -> None:
    """Spec decision 3: an audiobook made before the strip, by a version with no marks."""
    client, config = server(tmp_path)
    with client:
        made = make(client, NOTED, "notes.md")
        doc = made["doc"]["id"]
        path = config.work_root / doc / "audio.json"
        stored = json.loads(path.read_text(encoding="utf-8"))
        stored["sci2audio"] = "0.9.0"
        path.write_text(json.dumps(stored), encoding="utf-8")
        page = client.get(f"/documents/{doc}/listen").text
        assert 'id="marks-note"' in page
        assert len(items_of(strip_of(page))) == 3


# ---- a growing book (#724) -------------------------------------------------------------------

GROWING = (
    b"# Introduction\n\nThings happen.[^a]\n\n[^a]: Note one.\n\n"
    b"# Methods\n\nWe measured it.[^b]\n\n[^b]: Note two.\n\n"
    b"# Results\n\n" + GATE_TEXT.encode() + b"[^c]\n\n[^c]: Note three.\n"
)


def test_each_chapter_fragment_brings_the_strip_items_of_its_own_notes(tmp_path: Path) -> None:
    """The page draws the notes of the chapters it holds; each chapter's fragment brings the
    items of the notes its data holds, drawn as the page draws them."""
    book = start_growing(tmp_path, data=GROWING, name="paper.md")
    try:
        page = book.page()
        drawn = items_of(strip_of(page))
        data = player_data(page)
        assert list(drawn) == [n["block"] for n in data["notes"]]
        assert len(drawn) == 2  # the third note's chapter waits
        for n in range(len(data["chapters"])):
            part: dict[str, Any] = fragment(book, n).json()
            own = [note["block"] for note in part["notes"]]
            assert len(own) == 1
            assert list(items_of(part["strip"])) == own
            assert items_of(part["strip"]) == {own[0]: drawn[own[0]]}
        book.finish()
        last = fragment(book, 2).json()
        (third,) = last["notes"]
        assert words(items_of(last["strip"])[third["block"]]) == "Note three."
    finally:
        book.gate.set()
        wait(book.client, book.job)
