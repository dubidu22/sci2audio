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
    link_notes,
    make,
    note,
    player_data,
    readalong,
    record,
    server,
    two_notes,
)
from web_helpers import offline, wait  # noqa: F401 - fixture

from sci2audio import __version__
from sci2audio.app import JobSettings
from sci2audio.app.audiobook import Current, Located
from sci2audio.app.playable import ChapterRecord
from sci2audio.app.script import prepare_script
from sci2audio.core import Block, BlockKind, Document, Section
from sci2audio.extraction import extract_pdf, read_markdown
from sci2audio.layout import build_document
from sci2audio.output import ReadAlong
from sci2audio.output.readalong import ChapterTimes, ChunkTimes
from sci2audio.testing.documents import make_document
from sci2audio.web.player import Part, PlayerView, _parts, build_view, player_of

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


def test_a_note_left_out_on_prepare_is_an_item_drawn_as_the_text_draws_it() -> None:
    """Spec decision 14 (#2313): no chunk reads it, so its item marks no sentence and is
    "Not read", as its block in the text."""
    spans = [(0, 0, 9), (0, 11, 20), (0, 22, 27)]
    view = build_view(two_notes(), record(chunks=3, switched_off=frozenset()), readalong(spans))
    assert [n["left_out"] for n in view.data("doc")["notes"]] == [True, True]
    assert strip_blocks(view) == [[1, 2]]
    for item in view.chapters[0].strip:
        assert not item.block.read
        assert [piece.element for piece in item.block.pieces] == [None]
    assert [item.block for item in view.chapters[0].strip] == view.chapters[0].blocks[1:]


def test_a_left_out_note_printed_in_a_chapter_that_does_not_play_has_its_item() -> None:
    """#2313: the notes stand in a chapter of their own, which does not play (a book's end
    notes); the sentence holding the first note's mark does, so the strip draws the note
    though the text does not. The second note's mark is in no sentence that plays."""
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "It works.1 Done."),
            ("heading", "2 Two"),
            ("paragraph", "It holds.2"),
            ("heading", "Notes"),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1"),
            Block(BlockKind.FOOTNOTE, "2 Another.", label="2"),
        ],
        sections=[
            Section("1 One", 1, 0, 2),
            Section("2 Two", 1, 2, 4),
            Section("Notes", 1, 4, 7),
        ],
        tags={1: [(9, 10, "sup")], 3: [(9, 10, "sup")]},
    )
    data = readalong([(0, 0, 5), (1, 0, 9), (1, 11, 16)])
    view = build_view(document, record(chunks=3, switched_off=frozenset()), data)
    assert strip_blocks(view) == [[5]]
    (item,) = view.chapters[0].strip
    assert item.note.show.chunk == 1
    assert not item.block.read
    assert "".join(piece.text for piece in item.block.pieces) == "1 A note."
    # the text draws the chapter that plays, and no note of another
    assert [block.index for block in view.chapters[0].blocks] == [1]
    assert note_parts(view) == [(1, "1", "", 5)]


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


# ---- the printed mark at an item's start (#2459) ---------------------------------------------


def glued(made_with: str = "") -> PlayerView:
    """ "4A PCFG in CNF is dense.", a note printed with its mark glued to its first word,
    read in full, and "5 See https://example.org/a.", printed with a space, not read."""
    document = make_document(
        [
            ("paragraph", "It works.4 It holds.5"),
            Block(BlockKind.FOOTNOTE, "4A PCFG in CNF is dense.", label="4"),
            Block(BlockKind.FOOTNOTE, "5 https://example.org/a", label="5"),
        ],
        tags={0: [(9, 10, "sup"), (20, 21, "sup")]},
    )
    spans = [(0, 0, 9), (1, 0, 1), (1, 1, 24), (0, 11, 20)]
    return build_view(document, record(chunks=4, made_with=made_with), readalong(spans))


def leads(item: Any) -> list[tuple[str, str, bool]]:
    """Each part of the item's pieces (a piece without parts as one): text, mark, lead."""
    return [
        (part.text, part.mark, part.lead)
        for piece in item.pieces
        for part in piece.parts or (Part(piece.text),)
    ]


def test_an_item_sets_its_printed_mark_apart_as_a_part_of_its_own() -> None:
    """Only the strip's pieces: the text draws the note as before, and the words are the
    same."""
    for made_with in ("", __version__):
        view = glued(made_with)
        read, link = view.chapters[0].strip
        said = "said" if made_with else ""
        assert leads(read) == [("4", said, True), ("A PCFG in CNF is dense.", "", False)]
        assert leads(link) == [("5", "", True), (" https://example.org/a", "", False)]
        for item in (read, link):
            words = "".join(piece.text for piece in item.pieces)
            assert words == "".join(piece.text for piece in item.block.pieces)
            assert not any(part.lead for piece in item.block.pieces for part in piece.parts)
            elements = [piece.element for piece in item.block.pieces]
            assert [piece.element for piece in item.pieces] == elements


def test_an_item_whose_text_does_not_start_with_its_mark_has_no_part_set_apart() -> None:
    """A Markdown note: its block holds no printed mark."""
    document = build_document(read_markdown(NOTED, "notes.md"))
    blocks = [n for n, block in enumerate(document.blocks) if block.text.strip()]
    spans = [(n, 0, len(document.blocks[n].text)) for n in blocks]
    view = build_view(document, record(chunks=len(spans)), readalong(spans))
    items = [item for chapter in view.chapters for item in chapter.strip]
    assert len(items) == 3
    for item in items:
        assert not any(part.lead for piece in item.pieces for part in piece.parts)


# ---- the strip on the Listen page ------------------------------------------------------------


def strip_of(page: str) -> str:
    """The footnote strip's HTML, which stands after the text, at the foot of its column,
    minimised or not (#2310)."""
    found = re.search(
        r'<section class="footnote-strip(?: minimised)?" id="footnotes".*?</section>', page, re.S
    )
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


def test_each_read_note_s_item_has_play_this_footnote_drawn_disabled(tmp_path: Path) -> None:
    """Spec decision 12 (#2315): outside the note's words, named in the interface's language,
    also in a chapter's fragment of a growing book; drawn disabled until player.js runs, and
    shown by the stylesheet only while Skip footnotes is on."""
    client, _config = server(tmp_path)
    with client:
        made = make(client, NOTED, "notes.md")
        listen = f"/documents/{made['doc']['id']}/listen"
        strips = {"en": strip_of(client.get(listen).text)}
        strips["fragment"] = client.get(f"{listen}/chapters/0").json()["strip"]
        client.cookies.set("sci2audio-language", "de")
        strips["de"] = strip_of(client.get(listen).text)
        for which, strip in strips.items():
            name = "Diese Fußnote abspielen" if which == "de" else "Play this footnote"
            found = items_of(strip)
            assert len(found) == 3, which
            for html in found.values():
                (button,) = re.findall(r"<button[^>]*>", html.split("</p>")[1])
                assert f'aria-label="{name}" title="{name}" disabled>' in button, button
                assert 'class="icon-btn strip-play"' in button


def test_a_left_out_note_s_item_is_drawn_not_read_as_in_the_text(tmp_path: Path) -> None:
    """Spec decision 14 (#2313), after a real job with "Footnote texts" on: the item carries
    the text's "Not read" tag in the interface's language and marks no sentence to
    highlight; no hint and no note is in the audio."""
    client, _config = server(tmp_path)
    with client:
        made = make(client, NOTED, "notes.md", switched_off=[])
        assert made["job"]["state"] == "done", made["job"]
        page = client.get(f"/documents/{made['doc']['id']}/listen").text
        data = player_data(page)
        assert [n["left_out"] for n in data["notes"]] == [True] * 3
        assert [(n["hint"], n["first"], n["last"]) for n in data["notes"]] == [(None,) * 3] * 3
        assert not {chunk[3] for chunk in data["chunks"]} & {
            f"b{n['block']}" for n in data["notes"]
        }
        found = items_of(strip_of(page))
        assert list(found) == [n["block"] for n in data["notes"]]
        assert [words(html) for html in found.values()] == [
            "Not read: A short note.",
            "Not read: Second note. With two sentences.",
            "Not read: Third.",
        ]
        tag = '<span class="unread-tag" lang="en">Not read:</span>'
        for html in found.values():
            assert tag in html
            assert re.search(r'<p class="strip-note unread" lang="en">', html)
            assert "data-element" not in html
            assert "<button" not in html  # nothing of it is in the audio to play (#2315)
        client.cookies.set("sci2audio-language", "de")
        german = strip_of(client.get(f"/documents/{made['doc']['id']}/listen").text)
        assert german.count('<span class="unread-tag" lang="de">Nicht vorgelesen:</span>') == 3


def test_a_document_without_notes_draws_the_strip_minimised(tmp_path: Path) -> None:
    """Spec decision 16 (#2310): a thin bar labelled Footnotes, whose button brings the strip
    back with its quiet line; it replaces #2309's "always there"."""
    client, _config = server(tmp_path)
    with client:
        made = make(client, b"# One\n\nJust text here.\n", "plain.md")
        assert made["job"]["state"] == "done", made["job"]
        doc = made["doc"]["id"]
        response = client.get(f"/documents/{doc}/listen")
        assert response.context["strip"] is False
        strip = strip_of(response.text)
        assert strip.startswith(
            '<section class="footnote-strip minimised" id="footnotes"'
            ' aria-labelledby="footnotes-heading">'
        )
        assert '<h2 id="footnotes-heading">Footnotes</h2>' in strip_head(strip)
        assert 'id="footnotes-first"' in strip
        assert items_of(strip) == {}
        client.cookies.set("sci2audio-language", "de")
        german = strip_of(client.get(f"/documents/{doc}/listen").text)
        assert german.startswith('<section class="footnote-strip minimised" id="footnotes"')
        assert '<h2 id="footnotes-heading">Fußnoten</h2>' in german


def test_a_document_with_notes_draws_the_strip_shown(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        made = make(client, NOTED, "notes.md")
        response = client.get(f"/documents/{made['doc']['id']}/listen")
        assert response.context["strip"] is True
        assert strip_of(response.text).startswith('<section class="footnote-strip" id="footnotes"')


def strip_head(strip: str) -> str:
    """The strip's head: its name, the Skip footnotes switch, and the buttons that fold the
    strip to a bar and bring it back."""
    found = re.search(r'<div class="area-head strip-head">.*?</div>', strip, re.S)
    assert found is not None, "no head"
    return found[0]


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_strip_has_its_buttons_drawn_disabled_around_its_switch(
    tmp_path: Path, language: str
) -> None:
    """Spec decision 19 (#2310): Minimise and its bar's button, named, as icon buttons are,
    and drawn disabled until player.js wires them (#350). They stand in the strip's head
    after the Skip footnotes switch, which the bar keeps (spec decision 11); before it the
    arrows to an earlier and a later note (#2314, spec decision 13)."""
    minimise, restore, skip = {
        "en": ("Minimise the footnote strip", "Show the footnote strip", "Skip footnotes"),
        "de": ("Fußnotenstreifen minimieren", "Fußnotenstreifen zeigen", "Fußnoten überspringen"),
    }[language]
    earlier, later = {
        "en": ("Earlier footnote", "Later footnote"),
        "de": ("Frühere Fußnote", "Spätere Fußnote"),
    }[language]
    client, _config = server(tmp_path)
    with client:
        client.cookies.set("sci2audio-language", language)
        made = make(client, NOTED, "notes.md")
        head = strip_head(strip_of(client.get(f"/documents/{made['doc']['id']}/listen").text))
        buttons = re.findall(r"<button[^>]*>", head)
        assert buttons == [
            f'<button type="button" class="icon-btn" id="footnotes-back" aria-label="{earlier}"'
            f' title="{earlier}" aria-controls="footnotes-list" disabled>',
            f'<button type="button" class="icon-btn" id="footnotes-forward" aria-label="{later}"'
            f' title="{later}" aria-controls="footnotes-list" disabled>',
            f'<button type="button" class="icon-btn area-minimise" aria-label="{minimise}"'
            f' title="{minimise}" aria-keyshortcuts="B" disabled>',
            f'<button type="button" class="icon-btn area-restore" aria-label="{restore}"'
            f' title="{restore}" aria-keyshortcuts="B" disabled>',
        ]  # the key B does what either does (#2319)
        assert f'<label for="skip-notes">{skip}</label>' in head
        assert head.index('id="footnotes-heading"') < head.index('id="footnotes-back"')
        assert head.index('id="footnotes-forward"') < head.index('id="skip-notes"')
        assert head.index('id="skip-notes"') < head.index("area-minimise")


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_strip_has_its_handle_drawn_disabled_before_its_head(
    tmp_path: Path, language: str
) -> None:
    """#2312, spec decision 19: a horizontal separator between the text and the strip,
    named and pointing at the strip, drawn disabled with no focus until player.js gives it
    its values (#350); minimised, the strip keeps it beside its bar."""
    name, folded = {
        "en": ("Resize the footnote strip", "Minimised"),
        "de": ("Höhe des Fußnotenstreifens ändern", "Minimiert"),
    }[language]
    client, _config = server(tmp_path)
    with client:
        client.cookies.set("sci2audio-language", language)
        for data, name_ in ((NOTED, "notes.md"), (b"# One\n\nJust text here.\n", "plain.md")):
            made = make(client, data, name_)
            assert made["job"]["state"] == "done", made["job"]
            strip = strip_of(client.get(f"/documents/{made['doc']['id']}/listen").text)
            (handle,) = re.findall(r'<div [^>]*role="separator"[^>]*>', strip)
            assert handle == (
                f'<div class="area-handle" id="footnotes-handle" role="separator"'
                f' aria-orientation="horizontal" aria-controls="footnotes" aria-label="{name}"'
                f' data-minimised="{folded}" aria-disabled="true">'
            )
            assert strip.index('id="footnotes-handle"') < strip.index('class="area-head')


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


# ---- notes a step empties (#2459, spec decisions 13 and 14) ----------------------------------


def test_a_note_a_step_empties_is_a_not_read_item_and_its_mark_a_number() -> None:
    """The links step removes "2https://example.org/a" whole: its item is drawn as a note
    left out on Prepare, and its block leaves the text for its number."""
    spans = [(0, 0, 9), (1, 0, 1), (1, 2, 9), (0, 11, 20), (0, 22, 27), (3, 0, 11)]
    view = build_view(link_notes(), record(chunks=6, made_with=__version__), readalong(spans))
    assert strip_blocks(view) == [[1, 2]]
    _read, emptied = view.chapters[0].strip
    assert emptied.note.left_out
    assert not emptied.block.read
    assert note_parts(view) == [(0, "1", "cut", 1), (0, "2", "cut", 2)]
    assert [(block.index, block.strip) for block in view.chapters[0].blocks] == [
        (0, False),
        (1, True),
        (2, True),
        (3, False),
    ]


CORPUS = Path(__file__).resolve().parents[1] / "corpus" / "papers"


def corpus_view(name: str) -> tuple[Document, PlayerView]:
    """The Listen page's view of a corpus paper made with the default settings, one chunk
    per utterance, a second apart, as the audio job cuts them."""
    document = build_document(extract_pdf(CORPUS / name))
    settings = JobSettings()
    script = prepare_script(document, settings)
    chunks: list[ChunkTimes] = []
    chapters: list[ChapterTimes] = []
    for chapter in script.chapters:
        said = [u for u in chapter.utterances if not u.pause]
        if not chapter.selected or not said:
            continue
        first = len(chunks)
        for n, utterance in enumerate(said, start=first):
            joins = utterance.continues and n > first
            chunks.append(ChunkTimes(len(chapters), float(n), n + 0.5, utterance.span, joins))
        times = ChapterTimes(chapter.chapter.title, None, float(first), float(len(chunks)), first)
        chapters.append(times)
    data = ReadAlong(24000, float(len(chunks)), "Book.m4b", tuple(chapters), tuple(chunks))
    made = record(chunks=len(chunks), switched_off=settings.switched_off)
    return document, build_view(document, made, data)


@pytest.mark.parametrize(
    "name",
    [
        "arxiv2017-maass-privacyscore.pdf",  # 30 notes, 10 of them a link alone
        "acl2023-chi-plue.pdf",  # 7, footnote 5 a link alone
        "arxiv2021-jones-scaling-laws.pdf",  # 3, footnote 1 a link alone
    ],
)
def test_every_note_of_the_papers_with_link_notes_is_in_the_strip(name: str) -> None:
    document, view = corpus_view(name)
    footnotes = [n for n, b in enumerate(document.blocks) if b.kind is BlockKind.FOOTNOTE]
    assert sorted(block for blocks in strip_blocks(view) for block in blocks) == footnotes


# ---- whether the audiobook holds any note (spec decision 16, #2310) --------------------------


def test_the_flag_is_true_for_notes_read_and_for_notes_left_out_only() -> None:
    spans = [(0, 0, 3), (0, 3, 9), (1, 0, 1), (1, 2, 9), (0, 11, 20), (2, 0, 1), (2, 2, 10)]
    read = build_view(two_notes(), record(chunks=8), readalong([*spans, (0, 22, 27)], joins=[1]))
    assert read.strip is True
    # left out on Prepare: no chunk reads them, and the strip shows them all the same
    left = [(0, 0, 9), (0, 11, 20), (0, 22, 27)]
    out = build_view(two_notes(), record(chunks=3, switched_off=frozenset()), readalong(left))
    assert strip_blocks(out) == [[1, 2]]
    assert out.strip is True


def test_the_flag_is_false_without_a_note() -> None:
    document = make_document([("heading", "One"), ("paragraph", "Text.")])
    assert build_view(document, record(chunks=2), readalong([(0, 0, 3), (1, 0, 5)])).strip is False


@pytest.mark.parametrize("text", ["2 Another.", "2https://example.org/a"])
def test_the_flag_is_false_for_a_footnote_that_plays_but_never_shows(text: str) -> None:
    """#2459, replacing #2310's reason: the only note stands in the chapter that plays,
    left out on Prepare or emptied by the links step, and is marked only in a chapter that
    does not play, so no item ever comes and the strip opens minimised."""
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "It works."),
            Block(BlockKind.FOOTNOTE, text, label="2"),
            ("heading", "2 Two"),
            ("paragraph", "It holds.2"),
        ],
        sections=[Section("1 One", 1, 0, 3), Section("2 Two", 1, 3, 5)],
        tags={4: [(9, 10, "sup")]},
    )
    made = record(chunks=2, switched_off=frozenset())
    view = build_view(document, made, readalong([(0, 0, 5), (1, 0, 9)]))
    assert strip_blocks(view) == [[]]
    assert view.strip is False


def two_chapters(note_in_second: bool = True) -> Document:
    return make_document(
        [
            ("heading", "One"),
            ("paragraph", "Text."),
            ("heading", "Two"),
            ("paragraph", "More.1" if note_in_second else "More."),
            Block(BlockKind.FOOTNOTE, "1 A note.", label="1")
            if note_in_second
            else ("paragraph", "End."),
        ],
        sections=(Section("One", 1, 0, 2), Section("Two", 1, 2, 5)),
        tags={3: [(5, 6, "sup")]} if note_in_second else None,
    )


def played(document: Document, planned: tuple[int, ...] | None) -> PlayerView:
    """The first chapter played; with `planned`, a book still growing that the job was asked
    to make those chapters of."""
    data = readalong([(0, 0, 3), (1, 0, 5)])
    growing = None if planned is None else ChapterRecord(False, "", planned)
    current = Current(record(chunks=2), Located(Path("/book"), data), growing)
    view, _sentences = player_of(current, document, "digest", "doc", None)
    return view


def test_the_flag_is_true_for_a_note_in_a_chapter_still_planned() -> None:
    """A growing book does not flip when the chapter arrives: it opens shown (#2310)."""
    view = played(two_chapters(), (0, 1))
    assert [c.title for c in view.chapters] == ["One"]
    assert view.notes == []
    assert view.strip is True


def test_the_flag_is_false_for_a_note_only_in_a_chapter_not_asked_for() -> None:
    assert played(two_chapters(), (0,)).strip is False
    assert played(two_chapters(), None).strip is False  # a finished book of chapter one
    assert played(two_chapters(note_in_second=False), (0, 1)).strip is False


GROWING_LATE = (
    b"# Introduction\n\nThings happen.\n\n# Methods\n\nWe measured it.\n\n# Results\n\n"
    + GATE_TEXT.encode()
    + b"[^c]\n\n[^c]: Note three.\n"
)


def test_a_growing_book_whose_only_note_waits_in_a_later_chapter_draws_the_strip(
    tmp_path: Path,
) -> None:
    """Spec decision 16: the note lies in the third chapter, still being made; the strip is
    shown, with no item yet and its quiet line, so the chapter's arrival changes nothing."""
    book = start_growing(tmp_path, data=GROWING_LATE, name="paper.md")
    try:
        page = book.page()
        assert len(player_data(page)["chapters"]) == 2
        strip = strip_of(page)
        assert strip.startswith('<section class="footnote-strip" id="footnotes"')
        assert items_of(strip) == {}
        assert 'id="footnotes-first"' in strip
    finally:
        book.gate.set()
        wait(book.client, book.job)


# ---- the number at each mark (#2311, spec decisions 3 and 15) ------------------------------
# While the strip is shown a note's block leaves the text and its small number stays at each
# of its marks; a click on it shows the note in the strip. The server draws the number as a
# part of its own that names the note.


def test_a_mark_is_a_part_of_its_own_that_names_its_note() -> None:
    text = "It works.1 It holds."
    assert _parts(text, 0, len(text), frozenset(), (), notes=[(9, 10, 1)]) == (
        Part("It works."),
        Part("1", note=1),
        Part(" It holds."),
    )


def test_a_mark_the_voice_left_out_names_its_note_and_stays_cut() -> None:
    text = "It works.1 It holds."
    marks = [(9, 10, "cut", "")]
    assert _parts(text, 0, len(text), frozenset(), marks, notes=[(9, 10, 1)]) == (
        Part("It works."),
        Part("1", "cut", note=1),
        Part(" It holds."),
    )


def test_two_marks_of_one_note_both_name_it() -> None:
    """D-421: a note marked twice; each mark shows its number."""
    text = "It works.1 It holds.1"
    assert _parts(text, 0, len(text), frozenset(), (), notes=[(9, 10, 3), (20, 21, 3)]) == (
        Part("It works."),
        Part("1", note=3),
        Part(" It holds."),
        Part("1", note=3),
    )


def test_a_mark_beside_a_term_and_a_page_keeps_each_its_own() -> None:
    text = "An MLP1 works."
    assert _parts(text, 0, len(text), frozenset(), (), [(6, "4")], [(3, 6, 0)], [(6, 7, 2)]) == (
        Part("An "),
        Part("MLP", term=0),
        Part("", "page", "4"),
        Part("1", note=2),
        Part(" works."),
    )


def note_parts(view: PlayerView) -> list[tuple[int, str, str, int]]:
    """Every part that names a note: its block, its text, its mark and its note."""
    return [
        (block.index, part.text, part.mark, part.note)
        for chapter in view.chapters
        for block in chapter.blocks
        for piece in block.pieces
        for part in piece.parts
        if part.note is not None
    ]


SPANS = [(0, 0, 3), (0, 3, 9), (1, 0, 1), (1, 2, 9), (0, 11, 20), (2, 0, 1), (2, 2, 10)]


def test_the_view_names_the_note_at_each_mark_the_audiobook_cut() -> None:
    made = record(chunks=8, made_with=__version__)
    view = build_view(two_notes(), made, readalong([*SPANS, (0, 22, 27)], joins=[1]))
    assert view.marked
    assert note_parts(view) == [(0, "1", "cut", 1), (0, "2", "cut", 2)]


def test_an_older_audiobook_names_the_note_at_each_printed_mark() -> None:
    """Spec decision 3: an audiobook made by an earlier version draws no edits, and still
    shows the numbers."""
    view = build_view(two_notes(), record(chunks=8), readalong([*SPANS, (0, 22, 27)], joins=[1]))
    assert not view.marked
    assert note_parts(view) == [(0, "1", "", 1), (0, "2", "", 2)]


def test_each_mark_of_a_note_marked_twice_names_it() -> None:
    """D-421: a linked mark used twice is removed each time; each shows the number."""
    data = b"# Paper\n\nIt works.[^a] It holds.[^a] Done.\n\n[^a]: A short note.\n"
    document = build_document(read_markdown(data, "twice.md"))
    blocks = [n for n, block in enumerate(document.blocks) if block.text.strip()]
    spans = [(n, 0, len(document.blocks[n].text)) for n in blocks]
    view = build_view(document, record(chunks=len(spans)), readalong(spans))
    (note,) = [n for n in blocks if document.blocks[n].kind is BlockKind.FOOTNOTE]
    assert strip_blocks(view) == [[note]]
    found = note_parts(view)
    assert [(text, number) for _, text, _, number in found] == [("1", note), ("1", note)]
    assert len({block for block, *_ in found}) == 1


def test_a_note_the_strip_does_not_draw_names_no_mark_and_stays_in_the_text() -> None:
    """A note left out on the Prepare page that stands in the chapter that plays, marked only
    in a chapter that does not, shows at no time: its block stays in the text, and the mark
    of it inside the other note stays as it is."""
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "It works.1"),
            Block(BlockKind.FOOTNOTE, "1 A note.2", label="1"),
            Block(BlockKind.FOOTNOTE, "2 Another.", label="2"),
            ("heading", "2 Two"),
            ("paragraph", "It holds.2"),
        ],
        sections=[Section("1 One", 1, 0, 4), Section("2 Two", 1, 4, 6)],
        tags={1: [(9, 10, "sup")], 2: [(9, 10, "sup")], 5: [(9, 10, "sup")]},
    )
    data = readalong([(0, 0, 5), (1, 0, 9)])
    view = build_view(document, record(chunks=2, switched_off=frozenset()), data)
    assert strip_blocks(view) == [[2]]
    assert [number for *_, number in note_parts(view)] == [2]
    assert [(b.index, b.strip) for b in view.chapters[0].blocks] == [
        (1, False),
        (2, True),
        (3, False),
    ]


def test_a_left_out_note_leaves_the_text_for_its_number_as_a_read_one_does() -> None:
    """#2313, by #2311's rule: the strip draws it, so its block leaves the text while the
    strip is shown and its number stays at its mark."""
    spans = [(0, 0, 9), (0, 11, 20), (0, 22, 27)]
    view = build_view(two_notes(), record(chunks=3, switched_off=frozenset()), readalong(spans))
    assert note_parts(view) == [(0, "1", "", 1), (0, "2", "", 2)]
    assert [block.strip for block in view.chapters[0].blocks] == [False, True, True]


def test_a_note_the_strip_draws_is_marked_to_leave_the_text() -> None:
    view = build_view(two_notes(), record(chunks=8), readalong([*SPANS, (0, 22, 27)], joins=[1]))
    assert [(block.index, block.strip) for block in view.chapters[0].blocks] == [
        (0, False),
        (1, True),
        (2, True),
    ]


def test_the_listen_page_draws_each_number_and_marks_each_note_the_strip_draws(
    tmp_path: Path,
) -> None:
    """The number is a span that names its note, no tab stop and no button (D-298); the
    note's block carries the class the stylesheet hides while the strip is shown."""
    client, _config = server(tmp_path)
    with client:
        made = make(client, NOTED, "notes.md")
        page = client.get(f"/documents/{made['doc']['id']}/listen").text
        text = page.split('id="footnotes"')[0]
        data = player_data(page)
        blocks = [note["block"] for note in data["notes"]]
        numbers = re.findall(r'<span class="note-mark" data-note="(\d+)">(.*?)</span>', text)
        assert [int(block) for block, _ in numbers] == blocks
        assert [words(html) for _, html in numbers] == ["1", "2", "3"]
        # the voice left each mark out: it stays struck, what a screen reader hears outside
        assert all(html.startswith('<s class="cut">') for _, html in numbers)
        assert "tabindex" not in "".join(html for _, html in numbers)
        assert len(re.findall(r'<p class="block footnote in-strip"', text)) == len(blocks)
