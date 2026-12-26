"""The interface's pages (#77, D-244 to D-261): they render every step, escape what the
person opened, take every string from the table, and load nothing from outside the server.
The browser tests in `tests/browser/` drive the same pages with Playwright."""

from __future__ import annotations

import html
import json
import re
from importlib.resources import files
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pdf_maker import Text, glyph_number_pdf, image_only_pdf, joined_pdf, make_pdf, twin_pdf
from test_layout_language import german_pdf
from web_helpers import (
    ORIGIN,
    app_and_config,
    browser,
    offline,  # noqa: F401 - fixture
    paper_bytes,
    pdf_bytes,
    upload,
    wait,
)

from sci2audio.textprep import Category
from sci2audio.voices import download_plan
from sci2audio.web import pages
from sci2audio.web.i18n import strings

pytestmark = pytest.mark.usefixtures("offline")

WEB = files("sci2audio.web")
EXTERNAL = re.compile(r"(?i)(https?:)?//[a-z0-9.-]+\.[a-z]{2,}|url\(\s*['\"]?https?:")


@pytest.fixture
def server(tmp_path: Path) -> tuple[FastAPI, Any]:
    return app_and_config(tmp_path)


def client_of(server: tuple[FastAPI, Any]) -> TestClient:
    app, config = server
    client = browser(app, config)
    client.headers["Origin"] = ORIGIN  # as the page's own script sends
    return client


def analysed(client: TestClient, settings: dict[str, Any] | None = None) -> dict[str, Any]:
    doc = upload(client, paper_bytes(), "a &amp; b 'x'.pdf")
    body = {"kind": "script", "document": doc["id"], "settings": settings or {}}
    job = client.post("/api/v1/jobs", json=body).json()
    assert wait(client, job["id"])["state"] == "done"
    return doc


def main_part(text: str) -> str:
    return re.split(r'<main id="main"[^>]*>', text)[1].split("</main>")[0]


def test_the_start_page_lists_documents_and_the_voice(server: tuple[FastAPI, Any]) -> None:
    client = client_of(server)
    index = client.get("/")
    assert index.status_code == 200
    assert index.headers["content-type"].startswith("text/html")
    assert "<h1>Library</h1>" in index.text
    assert index.text.index('id="open-file"') < index.text.index('id="voice-notice"')
    assert "without a voice" in index.text
    assert "0 documents on this computer" in index.text
    assert "Your library is empty" in index.text  # the empty panel with its specimen (#389)
    assert '<span class="cut">(Smith et al., 2020)</span>' in index.text
    assert "The voice isn\N{RIGHT SINGLE QUOTATION MARK}t installed yet." in index.text
    size = strings("en").size(download_plan(["en"]).total_bytes)
    assert f"download a voice once (about {size} for English)" in index.text
    assert 'href="/voice">Set up the voice</a>' in index.text
    assert 'id="documents"' not in index.text  # no table while there is nothing to list
    assert 'accept=".epub,.markdown,.md,.pdf,.txt"' in index.text
    assert "sci2audio reads EPUB, MARKDOWN, MD, PDF, TXT files" in index.text
    assert 'id="open-text"' in index.text  # text files are read, so pasted text is (#74)
    doc = upload(client, pdf_bytes(), "a &amp; b 'x'.pdf")
    page = client.get("/").text
    assert "a &amp;amp; b &#39;x&#39;.pdf" in page
    assert f'href="/documents/{doc["id"]}"' in page
    assert "1 document on this computer" in page
    row = page.split(f'<tr id="row-{doc["id"]}"')[1].split("</tr>")[0]
    assert '<span class="chip idle" data-state="new">' in row
    assert "Not analysed yet" in row
    assert 'id="no-documents" aria-labelledby="empty-h" hidden' in page


def test_the_paste_box_appears_once_text_files_are_read(
    server: tuple[FastAPI, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pages, "supported_suffixes", lambda: [".pdf", ".txt"])
    assert 'id="open-text"' in client_of(server).get("/").text


def test_a_document_before_its_analysis(server: tuple[FastAPI, Any]) -> None:
    client = client_of(server)
    doc = upload(client, pdf_bytes(), "paper.pdf")
    page = client.get(f"/documents/{doc['id']}").text
    assert "This document has not been analysed yet." in page
    assert 'id="analyse"' in page
    assert 'data-blocked="needs_analysis"' in page
    assert "Analyse the document first." in page


def test_the_document_page_shows_the_report_with_switches_and_chapters(
    server: tuple[FastAPI, Any],
) -> None:
    client = client_of(server)
    doc = analysed(client)
    page = client.get(f"/documents/{doc['id']}").text
    assert 'id="effects"' in page
    assert 'href="#examples-citations"' in page
    assert 'id="examples-citations"' in page
    for n, heading in enumerate(
        ("Check what will be read", "Choose a voice", "Make the audiobook"), start=1
    ):
        assert f'<span class="n">{n}</span> {heading}</h2>' in page
    for category in Category:  # one control per category (UC-02): a switch or, for the three
        # notice kinds, the choices of `test_web_prepare.py` (#2331)
        assert f'id="category-{category}"' in page
    assert re.search(r'id="category-footnote-texts" name="category" value="footnote-texts" ', page)
    assert 'id="category-citations" name="category" value="citations" checked' in page
    assert 'name="chapter" value="0" checked' in page
    assert re.search(r'name="chapter" value="2" aria', page)  # the reference list
    assert "reference list, not read by default" in page
    assert "Choose all" in page
    assert "Choose none" in page
    shown = json.loads(html.unescape(re.search(r'data-shown="([^"]*)"', page)[1]))
    assert shown == {"switched_off": ["footnote-texts"], "chapters": [0, 1], "language": ""}
    # the latest analysis' files, saved rather than shown (D-255)
    assert f"/api/v1/documents/{doc['id']}/files/a%20%26amp%3B%20b%20%27x%27.report.md" in page
    assert "?download=true" in page
    # voice not installed: the steps say so and the start button explains why (D-252)
    assert 'data-blocked="needs_voice"' in page
    assert 'aria-disabled="true"' in page
    assert 'id="preview"' not in page
    assert 'type="range" id="speed" name="speed" min="0.50" max="2.00" step="0.01"' in page
    assert str(server[1].output_folder) in page
    # the pace of spelled-out abbreviations, Normal by default (#295)
    assert "Spelled-out abbreviations" in page
    assert 'id="letter-pace-normal" name="letter-pace" value="normal" checked' in page
    assert re.search(r'id="letter-pace-slower" name="letter-pace" value="slower">', page)


def test_each_edit_has_one_effect_and_only_applied_edits_count_as_heard() -> None:
    base = {"status": "accepted", "spoken": True, "category": "citations", "original": "A"}
    edits = [
        dict(base, kind="remove"),
        dict(base, kind="replace", category="formulas", said="Formula skipped."),
        dict(base, kind="replace", said="B"),
        dict(base, kind="replace", said="C"),
        dict(base, kind="remove", spoken=False),
        dict(base, kind="remove", status="switched-off", spoken=False),
    ]
    groups = pages._effects(edits, [], strings("en"))
    assert [g["count"] for g in groups] == [1, 1, 2, 2]
    assert sum(g["count"] for g in groups if g["active"]) == 4
    assert groups[0]["example"].said == "not read"
    assert groups[1]["example"].said == "Formula skipped."
    assert groups[2]["example"].said == "B"


def test_prepare_offers_the_next_steps_before_the_chapter_list(
    server: tuple[FastAPI, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    client = client_of(server)
    doc = analysed(client)
    url = f"/documents/{doc['id']}"
    missing = client.get(url).text.split('id="choices"')[0]
    assert "2 of 3" in missing
    assert "Set up the voice" in missing
    assert 'href="#preview-text"' not in missing
    monkeypatch.setattr(pages, "missing_files", lambda folder: [])
    page = client.get(url).text.split('id="choices"')[0]
    assert "Heart" in page
    assert "1.00" in page
    for destination in ("changes", "preview-text", "step-make"):
        assert f'href="#{destination}"' in page


def test_the_kinds_of_change_this_text_has_none_of_are_folded_away(
    server: tuple[FastAPI, Any],
) -> None:
    """#1513: a kind with no change in this text can still be chosen, inside one closed line;
    a kind with changes says only the counts that are not zero."""
    client = client_of(server)
    page = client.get(f"/documents/{analysed(client)['id']}").text
    fold = re.search(r'<details class="cats-empty" id="kinds-empty">(.*?)</details>', page, re.S)
    assert fold
    inside = fold[1]
    # a switch, or the choices of a notice kind (#2331)
    control = r'<(?:input type="checkbox" role="switch"|fieldset)[^>]* id="category-([a-z-]+)"'
    folded = re.findall(control, inside)
    assert folded
    assert "citations" not in folded  # the paper has one
    assert f"<span>{len(folded)} kinds of change that change nothing in this text</span>" in inside
    assert inside.count(">nothing in this text</span>") == len(folded)
    assert sorted(re.findall(control, page)) == sorted(Category)
    assert re.search(r'id="counts-citations">1 heard</span>', page)
    assert "0 heard" not in page
    assert "0 set aside" not in page
    client.cookies.set("sci2audio-language", "de")
    german = client.get(f"/documents/{analysed(client)['id']}").text
    line = f"<span>{len(folded)} Arten von Änderung, die in diesem Text nichts ändern</span>"
    assert line in german
    assert re.search(r'id="counts-citations">1 hörbar</span>', german)


def test_a_folded_kind_switched_away_from_its_default_opens_the_fold(
    server: tuple[FastAPI, Any],
) -> None:
    """#1513: a choice the person made is never hidden behind a closed line."""
    client = client_of(server)
    doc = analysed(client, {"switched_off": ["footnote-texts", "links"]})
    page = client.get(f"/documents/{doc['id']}").text
    assert '<details class="cats-empty" id="kinds-empty" open>' in page


def test_the_voice_step_names_where_the_licences_are(server: tuple[FastAPI, Any]) -> None:
    """#1513: the licence text of the voice files is on the Voices page, not in step 2."""
    client = client_of(server)
    page = client.get(f"/documents/{analysed(client)['id']}").text
    assert (
        '<p class="hint" id="voice-licence">Licences of the voice files: '
        '<a href="/voice">on the Voices page</a></p>'
    ) in page
    assert "Apache License" not in page


def test_the_letter_pace_starts_from_the_saved_one(server: tuple[FastAPI, Any]) -> None:
    client = client_of(server)
    assert client.put("/api/v1/settings", json={"letter_pace": "slowest"}).status_code == 200
    doc = analysed(client)
    page = client.get(f"/documents/{doc['id']}").text
    assert 'value="slowest" checked' in page
    assert 'value="normal" checked' not in page


def test_the_controls_start_from_the_report_on_screen(server: tuple[FastAPI, Any]) -> None:
    client = client_of(server)
    doc = analysed(client, {"switched_off": ["citations"], "chapters": [1]})
    page = client.get(f"/documents/{doc['id']}").text
    assert re.search(r'value="citations" aria', page)  # unchecked
    assert 'value="footnote-texts" checked' in page  # the report's choice, not the default
    assert re.search(r'name="chapter" value="0" aria', page)
    assert 'name="chapter" value="1" checked' in page
    shown = json.loads(html.unescape(re.search(r'data-shown="([^"]*)"', page)[1]))
    assert shown == {"switched_off": ["citations"], "chapters": [1], "language": ""}


def test_make_is_blocked_while_the_report_has_no_chapter_chosen(
    server: tuple[FastAPI, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pages, "missing_files", lambda folder: [])
    client = client_of(server)
    doc = analysed(client, {"chapters": []})
    page = client.get(f"/documents/{doc['id']}").text
    assert 'data-blocked="needs_chapters"' in page
    assert "Choose at least one chapter and update the analysis." in page
    doc = analysed(client, {"chapters": [1]})
    assert 'data-blocked=""' in client.get(f"/documents/{doc['id']}").text


GLYPH_LINES = [
    "Das Buch wurde in einer Zeit geschrieben, in der die Arbeit in den Quartieren",
    "neu gedacht werden musste. Die Menschen, die dort leben, kennen ihre Nachbarn,",
]


def analysed_file(client: TestClient, data: bytes, name: str) -> dict[str, Any]:
    doc = upload(client, data, name)
    body = {"kind": "script", "document": doc["id"], "settings": {}}
    job = client.post("/api/v1/jobs", json=body).json()
    assert wait(client, job["id"])["state"] == "done"
    return doc


def test_a_pdf_of_glyph_numbers_says_so_and_blocks_make(
    server: tuple[FastAPI, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """#442 part B: step 1 names the pages in the page's language, and "Make the audiobook"
    is blocked with its reason, whatever else is ready (D-291)."""
    monkeypatch.setattr(pages, "missing_files", lambda folder: [])
    client = client_of(server)
    doc = analysed_file(client, joined_pdf(*[glyph_number_pdf(GLYPH_LINES)] * 3), "glyphs.pdf")
    page = main_part(client.get(f"/documents/{doc['id']}").text)
    callout = re.search(r'<div class="callout bad" id="unreadable">.*?</div></div>', page, re.S)
    assert callout is not None
    assert (
        "The text of 3 pages can&#39;t be read (1\u20133): the PDF&#39;s fonts give glyph numbers "
        "or wrong letters instead of the text. That is most of the document, so sci2audio "
        "makes no audiobook from it."
    ) in callout[0]
    assert 'data-blocked="needs_text"' in page
    assert "The text of this PDF can&#39;t be read, so no audiobook is made from it." in page
    client.cookies.set("sci2audio-language", "de")
    page = main_part(client.get(f"/documents/{doc['id']}").text)
    assert "Der Text von 3 Seiten lässt sich nicht lesen (1\u20133)" in page
    assert "Der Text dieser PDF lässt sich nicht lesen, deshalb wird kein Hörbuch" in page


def test_a_glyph_number_page_among_plain_pages_is_a_warning_only(
    server: tuple[FastAPI, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pages, "missing_files", lambda folder: [])
    client = client_of(server)
    plain = make_pdf(
        [Text("A plain line of English text that reads well.", 72, 100 + 14 * k) for k in range(8)]
    )
    data = joined_pdf(plain, glyph_number_pdf(GLYPH_LINES), plain)
    doc = analysed_file(client, data, "mixed.pdf")
    page = main_part(client.get(f"/documents/{doc['id']}").text)
    assert '<div class="callout warn" id="unreadable">' in page
    assert "The text of page 2 can&#39;t be read" in page
    assert "Leave the chapters on that page out." in page
    assert 'data-blocked="needs_text"' not in page
    client.cookies.set("sci2audio-language", "de")
    page = main_part(client.get(f"/documents/{doc['id']}").text)
    assert "Der Text von Seite 2 lässt sich nicht lesen" in page


def test_a_readable_document_shows_no_unreadable_callout(server: tuple[FastAPI, Any]) -> None:
    client = client_of(server)
    doc = analysed(client)
    page = client.get(f"/documents/{doc['id']}").text
    assert 'id="unreadable"' not in page
    assert 'id="picture-pages"' not in page
    assert 'id="recovered-pages"' not in page


TWIN_LINES = [
    "The book was written in 1980, at a time when the work in the neighbourhoods had to be",
    "thought anew (see pages 12-14). The people who live there know what is missing: 3/4 of",
]


def test_pages_read_from_letter_shapes_are_named_and_may_hold_mistakes(
    server: tuple[FastAPI, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """#618, AC-442.9: step 1 names the pages whose letters were recognised from their
    shapes and says the text may hold mistakes, in the page's language; making the
    audiobook is not blocked by it."""
    monkeypatch.setattr(pages, "missing_files", lambda folder: [])
    client = client_of(server)
    data = joined_pdf(twin_pdf(TWIN_LINES), twin_pdf(TWIN_LINES, "arial"), twin_pdf(TWIN_LINES))
    doc = analysed_file(client, data, "twins.pdf")
    page = main_part(client.get(f"/documents/{doc['id']}").text)
    callout = re.search(
        r'<div class="callout warn" id="recovered-pages">.*?</div></div>', page, re.S
    )
    assert callout is not None
    assert (
        "The text of 3 pages was recognised from the shapes of its letters (1\u20133): the "
        "PDF&#39;s fonts give glyph numbers there instead of letters. The recognised text may "
        "hold mistakes."
    ) in callout[0]
    assert 'id="unreadable"' not in page
    assert 'data-blocked="needs_text"' not in page
    client.cookies.set("sci2audio-language", "de")
    page = main_part(client.get(f"/documents/{doc['id']}").text)
    assert (
        "Der Text von 3 Seiten wurde an der Form seiner Buchstaben erkannt (1\u20133): Die "
        "Schriften der PDF geben dort Glyphennummern statt Buchstaben. Der erkannte Text kann "
        "Fehler enthalten."
    ) in page


def test_one_page_read_from_letter_shapes_is_named_alone(
    server: tuple[FastAPI, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pages, "missing_files", lambda folder: [])
    client = client_of(server)
    plain = make_pdf(
        [Text("A plain line of English text that reads well.", 72, 100 + 14 * k) for k in range(8)]
    )
    doc = analysed_file(client, joined_pdf(plain, twin_pdf(TWIN_LINES)), "twin.pdf")
    assert (
        "The text of page 2 was recognised from the shapes of its letters: the PDF&#39;s fonts "
        "give glyph numbers there instead of letters. The recognised text may hold mistakes."
    ) in recovered_callout(client, doc)
    client.cookies.set("sci2audio-language", "de")
    assert "Der Text von Seite 2 wurde an der Form seiner Buchstaben erkannt: Die" in (
        recovered_callout(client, doc)
    )


def recovered_callout(client: TestClient, doc: dict[str, Any]) -> str:
    """The recognised-pages callout alone: the report's warning list on the same page holds
    the English text too (#1086)."""
    page = main_part(client.get(f"/documents/{doc['id']}").text)
    callout = re.search(
        r'<div class="callout warn" id="recovered-pages">.*?</div></div>', page, re.S
    )
    assert callout is not None
    return callout[0]


def test_scanned_pages_among_text_pages_are_named(server: tuple[FastAPI, Any]) -> None:
    """#186: pages of pictures only are named in the interface language."""
    client = client_of(server)
    plain = make_pdf(
        [Text("A plain line of English text that reads well.", 72, 100 + 14 * k) for k in range(8)]
    )
    data = joined_pdf(plain, image_only_pdf(), image_only_pdf(), plain)
    doc = analysed_file(client, data, "scans.pdf")
    page = main_part(client.get(f"/documents/{doc['id']}").text)
    callout = re.search(r'<div class="callout warn" id="picture-pages">.*?</div></div>', page, re.S)
    assert callout is not None
    assert (
        "2 pages hold no text, only pictures (2, 3; scanned pages?), so nothing on them is read."
    ) in callout[0]
    client.cookies.set("sci2audio-language", "de")
    page = main_part(client.get(f"/documents/{doc['id']}").text)
    assert (
        "2 Seiten enthalten keinen Text, nur Bilder (2, 3; eingescannte Seiten?), deshalb wird "
        "darauf nichts gelesen."
    ) in page


def test_every_proposed_change_is_listed_with_its_fate(
    server: tuple[FastAPI, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    client = client_of(server)
    doc = analysed(client)
    page = client.get(f"/documents/{doc['id']}").text
    # the line that opens a kind's changes shows the count; the kind's name, already on the
    # switch above it, is in the line for a screen reader only (#1587)
    assert (
        '<span>Show 1 change<span class="name-sr">: Citations: author-year and numbered '
        "citations</span></span></summary>"
    ) in page
    assert '<span>Show 2 changes<span class="name-sr">: Reference list: left out</span>' in page
    assert "<span>Citations: author-year and numbered citations: 1 change</span>" not in page
    # the table's region keeps the kind's name with the count
    assert 'aria-label="Citations: author-year and numbered citations: 1 change"' in page
    client.cookies.set("sci2audio-language", "de")
    german = client.get(f"/documents/{doc['id']}").text
    assert '<span>1 Änderung zeigen<span class="name-sr">: ' in german
    assert '<span>2 Änderungen zeigen<span class="name-sr">: ' in german
    client.cookies.set("sci2audio-language", "en")
    assert "(Smith, 2020)" in page
    assert "<td>applied</td>" in page
    assert "<td>not read: its chapter is not chosen</td>" in page  # the reference list's
    assert '<td class="text read gone">not read</td>' in page
    assert "The page shows the first" not in page
    monkeypatch.setattr(pages, "EDITS_SHOWN", 1)
    page = client.get(f"/documents/{doc['id']}").text
    assert "The page shows the first 1 of 2." in page


def test_the_voice_step_once_the_voice_is_installed(
    server: tuple[FastAPI, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pages, "missing_files", lambda folder: [])
    client = client_of(server)
    doc = analysed(client)
    page = client.get(f"/documents/{doc['id']}").text
    assert 'id="preview"' in page
    assert "This is how this voice reads your text." in page  # #18's preview sentence
    assert 'maxlength="300"' in page
    assert 'data-blocked=""' in page
    assert "Heart, American English, female (default)" in page
    assert "George, British English, male" in page
    assert page.index("(default)") < page.index("George")  # the default voice first
    # the licence text is on the Voices page, which step 2 links to (#1513)
    assert '<a href="/voice">on the Voices page</a>' in page
    assert (
        "Kokoro-82M model and voices by hexgrad: Apache License 2.0." in client.get("/voice").text
    )


def test_a_german_text_starts_with_the_german_voice(
    server: tuple[FastAPI, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """#211, D-469: the page starts with the voice the job would use, and its preview
    sentence is in that voice's language; a missing German pack is named."""
    german = list(download_plan(["de"]).files)
    monkeypatch.setattr(pages, "missing_files", lambda folder: german)
    client = client_of(server)
    doc = analysed(client, {"language": "de"})
    page = client.get(f"/documents/{doc['id']}").text
    assert re.search(r'<option value="dm_thorsten" data-language="de-DE" selected>', page)
    assert "Thorsten, German, male (default for German)" in page
    assert 'lang="de"' in page
    assert "So liest diese Stimme Ihren Text vor." in page
    assert "The voice for German is not installed yet." in page
    assert 'data-blocked="needs_voice"' in page  # its job would need the German files
    assert 'id="preview"' in page  # the English voices can still be heard
    english = client.get(f"/documents/{analysed(client)['id']}").text
    assert 'data-blocked=""' in english
    assert re.search(r'<option value="af_heart" data-language="en-US" selected>', english)
    assert "This is how this voice reads your text." in english
    assert (
        "<strong>Not every voice is installed yet.</strong> Missing: German."
        in client.get("/").text
    )


def test_the_document_page_says_where_the_language_came_from(
    server: tuple[FastAPI, Any],
) -> None:
    """D-499: the text's language and its source, in the page's language."""
    client = client_of(server)
    guessed = analysed(client)  # an untagged PDF too short to tell its language (D-495)
    page = client.get(f"/documents/{guessed['id']}").text
    assert (
        "Language of the text: English (the text did not show whether it is English or German)."
        in page
    )
    assert 'aria-describedby="text-language voice-language voice-licence"' in page
    chosen = analysed(client, {"language": "de"})
    assert "Language of the text: German (your setting)." in (
        client.get(f"/documents/{chosen['id']}").text
    )
    client.cookies.set("sci2audio-language", "de")
    assert "Sprache des Textes: Deutsch (Ihre Einstellung)." in (
        client.get(f"/documents/{chosen['id']}").text
    )
    german = upload(client, german_pdf(), "studie.pdf")
    body = {"kind": "script", "document": german["id"], "settings": {}}
    job = client.post("/api/v1/jobs", json=body).json()
    assert wait(client, job["id"])["state"] == "done"
    assert "Sprache des Textes: Deutsch (aus dem Text erkannt)." in (
        client.get(f"/documents/{german['id']}").text
    )


def test_a_text_that_does_not_tell_its_language_says_so_in_the_pages_words(
    server: tuple[FastAPI, Any],
) -> None:
    """#1511: the page says it in its own language and points to the choice on the form,
    not to the command line; the button beside the choice is drawn hidden."""
    client = client_of(server)
    guessed = analysed(client)  # an untagged PDF too short to tell its language (D-495)
    page = client.get(f"/documents/{guessed['id']}").text
    assert 'id="language-unsure"' in page
    assert "could not tell from the text whether it is English or German" in page
    assert '<a href="#language">Choose the language of the text</a>' in page
    assert "--language" not in page
    assert '<p class="buttons" id="language-update" hidden>' in page
    chosen = analysed(client, {"language": "de"})
    assert 'id="language-unsure"' not in client.get(f"/documents/{chosen['id']}").text
    client.cookies.set("sci2audio-language", "de")
    german = client.get(f"/documents/{guessed['id']}").text
    assert "konnte am Text nicht erkennen, ob er englisch oder deutsch ist" in german
    assert '<a href="#language">Sprache des Textes wählen</a>' in german
    assert "could not tell" not in german


def test_a_report_from_before_v1_1_shows_no_language_line(server: tuple[FastAPI, Any]) -> None:
    client = client_of(server)
    assert pages._language_note({"language": "en"}, strings("en")) is None
    assert pages._language_note(None, strings("en")) is None
    note = pages._language_note({"language": "fr", "language_source": "file"}, strings("en"))
    assert note == "Language of the text: fr (as the file states)."
    assert client.get("/").status_code == 200


def test_the_job_pages(server: tuple[FastAPI, Any]) -> None:
    client = client_of(server)
    doc = upload(client, pdf_bytes(), "paper.pdf")
    job = client.post("/api/v1/jobs", json={"kind": "script", "document": doc["id"]}).json()
    wait(client, job["id"])
    page = client.get(f"/jobs/{job['id']}").text
    assert "Analysis of paper.pdf" in page
    assert f'data-events="/api/v1/jobs/{job["id"]}/events"' in page
    assert ">done<" in page
    assert 'href="/documents/' in page


def test_the_voice_setup_page_shows_the_whole_download(server: tuple[FastAPI, Any]) -> None:
    client = client_of(server)
    page = client.get("/voice").text
    assert "Set up the voice" in page
    assert "kokoro-v1_0.pth" in page
    assert "model.pth" in page  # the German pack (#211)
    # one panel per voice pack (D-468), named, with its state as icon and word (#390)
    names = re.findall(r'<h2 id="pack-(en|de)-name">([^<]*)</h2>', page)
    assert names == [
        ("en", "English voices (Kokoro)"),
        ("de", "German voice Thorsten (Kokoro, by Thorsten-Voice)"),
    ]
    assert page.count('<span class="chip idle"><svg') == 2
    assert page.count("Not installed</span>") == 2
    hosts = re.findall(r"<li>([^<]*)</li>", page.split('aria-labelledby="hosts-intro"')[1])
    assert hosts[:2] == ["github.com", "huggingface.co"]  # with their redirect hosts after
    assert 'id="voice-consent" name="consent" required' in page
    assert re.search(r'data-plan="[0-9a-f]{64}"', page)


def test_standard_setup_precedes_the_catalogue_in_both_languages(
    server: tuple[FastAPI, Any],
) -> None:
    client = client_of(server)
    for language in ("en", "de"):
        page = client.get(f"/language?language={language}&back=/voice", follow_redirects=True).text
        setup = page.split('id="pack-en"')[0]
        assert 'id="voice-consent"' in setup
        assert 'href="#pack-en"' in setup
        assert 'href="#pack-de"' in setup
        assert 'id="hosts-intro"' in setup
        assert "github.com" in setup
        assert "huggingface.co" in setup
        assert 'name="consent" required' in setup
        assert 'name="consent" checked' not in setup


def test_each_voice_file_shows_once_in_its_packs_panel(server: tuple[FastAPI, Any]) -> None:
    page = client_of(server).get("/voice").text
    plan = download_plan()
    for language in ("en", "de"):
        panel = page.split(f'<section class="pack" id="pack-{language}"')[1].split("</section>")[0]
        shown = re.findall(r"<tr><td><code>([^<]*)</code></td>", panel)
        assert shown == [f.target for f in plan.files if f.pack == language], language
        for file in plan.files:
            if file.pack == language:
                assert f'<td lang="en">{html.escape(file.licence)}</td>' in panel
    every = re.findall(r"<tr><td><code>([^<]*)</code></td>", page)
    assert sorted(every) == sorted(f.target for f in plan.files)  # each file once
    size = strings("en").size(plan.total_bytes)
    assert f"Download the voice ({size})</button>" in page


def install_pack(config: Any, pack: str) -> None:
    """The pack's files in place at their right sizes, nothing written in them."""
    from sci2audio.voices.download import SPACY_MODEL, SPACY_MODEL_VERSION

    for file in download_plan().files:
        if file.pack != pack:
            continue
        path = config.models_dir / file.target
        if file.unpack:
            record = path / f"{SPACY_MODEL}-{SPACY_MODEL_VERSION}.dist-info" / "RECORD"
            record.parent.mkdir(parents=True, exist_ok=True)
            record.write_text("", encoding="utf-8")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("wb") as stream:
                stream.truncate(file.size)  # the right size, nothing written


def test_the_download_button_names_what_is_still_missing(server: tuple[FastAPI, Any]) -> None:
    """With the English pack in place, the button names the German pack's size, not the
    whole download's: the download skips the files already there (#421)."""
    _app, config = server
    plan = download_plan()
    install_pack(config, "en")
    page = client_of(server).get("/voice").text
    s = strings("en")
    german = sum(f.size for f in plan.files if f.pack == "de")
    assert 0 < german < plan.total_bytes
    assert s.size(german) != s.size(plan.total_bytes)
    setup = page.split('id="pack-en"')[0]
    assert f"{s.size(german)} left to download" in setup
    assert f"Download the voice ({s.size(german)})</button>" in setup
    assert f"Download the voice ({s.size(plan.total_bytes)})" not in page
    english = page.split('<section class="pack" id="pack-en"')[1].split("</section>")[0]
    german_panel = page.split('<section class="pack" id="pack-de"')[1].split("</section>")[0]
    assert "Installed" in english
    assert "Not installed" in german_panel


def test_each_voice_has_a_card_and_a_missing_pack_shows_what_it_would_download(
    server: tuple[FastAPI, Any],
) -> None:
    """#419: an installed voice's card plays the document page's sample sentence of its
    language. Missing voices share one pack size and play nothing (#2604)."""
    from sci2audio.voices import VOICES, preview_text

    _app, config = server
    client = client_of(server)
    nothing = client.get("/voice").text  # each missing pack names its own size
    plan = download_plan()
    for pack in ("en", "de"):
        size = strings("en").size(sum(f.size for f in plan.files if f.pack == pack))
        panel = nothing.split(f'<section class="pack" id="pack-{pack}"')[1].split("</section>")[0]
        assert panel.count(f"Not installed: {size} to download</p>") == 1
        assert "voice-play" not in panel
    install_pack(config, "en")
    page = client.get("/voice").text
    english = page.split('<section class="pack" id="pack-en"')[1].split("</section>")[0]
    german = page.split('<section class="pack" id="pack-de"')[1].split("</section>")[0]
    cards = re.findall(r'<li class="voice-card[^"]*" id="voice-([a-z_]+)">', page)
    assert sorted(cards) == sorted(v.id for v in VOICES)  # one card each
    assert cards[0] == "af_heart"  # the default first
    heart = english.split('id="voice-af_heart"')[1].split("</li>")[0]
    assert "<h3>Heart</h3>" in heart
    assert '<p class="about">American English, female (default)</p>' in heart
    button = re.search(r'<button type="button" class="voice-play"[^>]*>', heart)
    assert button is not None
    assert 'data-voice="af_heart"' in button[0]
    assert f'data-text="{html.escape(preview_text("en"))}"' in button[0]
    assert 'aria-label="Play a sample of Heart"' in button[0]
    assert button[0].endswith(" disabled>")  # app.js wires it (#350, #427)
    assert english.count('class="voice-play"') == len(cards) - 1
    # The pack owns the download. No individual card offers a download or a sample.
    thorsten = german.split('id="voice-dm_thorsten"')[1].split("</li>")[0]
    assert 'class="voice-card missing"' in german
    assert "voice-play" not in german
    size = strings("en").size(sum(f.size for f in download_plan().files if f.pack == "de"))
    assert f"Not installed: {size} to download</p>" in german
    assert size not in thorsten
    assert page.count('<audio id="voice-sample" hidden></audio>') == 1
    client.cookies.set("sci2audio-language", "de")
    deutsch = client.get("/voice").text
    assert '<p class="about">Deutsch, männlich (Standard)</p>' in deutsch
    assert 'aria-label="Hörprobe abspielen: Heart"' in deutsch
    assert "Nicht installiert: " in deutsch


def test_missing_documents_and_jobs_answer_404_pages(server: tuple[FastAPI, Any]) -> None:
    client = client_of(server)
    for path in ("/documents/0123456789abcdef", "/documents/<b>", "/jobs/<b>"):
        response = client.get(path)
        assert response.status_code == 404
        assert "Not found" in response.text
        assert "<b>" not in main_part(response.text)


def test_a_running_job_is_named_on_every_page(server: tuple[FastAPI, Any]) -> None:
    import threading

    app, _ = server
    client = client_of(server)
    gate = threading.Event()

    def work(job: Any) -> list[Path]:
        gate.wait(10)
        return []

    from sci2audio.web.jobs import JobKind

    state = app.state.sci2audio
    job = state.board.start(JobKind.VOICES, None, None, work, cancellable=False)
    try:
        for path in ("/", "/voice", "/privacy", "/settings"):
            # the rail's shelf names it, links it and shows how far it is (#387)
            page = client.get(path).text
            rail = page.split('<nav class="rail"')[1].split("</nav>")[0]
            assert "Reading and recent" in rail, path
            assert f'<a href="/jobs/{job.id}" id="shelf-job"' in rail, path
            assert '<span class="t">Voice download</span>' in rail, path
            assert re.search(r'<progress class="meter" id="shelf-job-bar" max="100"', rail)
        assert (
            'aria-current="page"'
            in client.get(f"/jobs/{job.id}").text.split('id="shelf-job"')[1].split(">")[0]
        )
    finally:
        gate.set()
        job.join(10)


# --- the string table (D-256): see test_web_languages.py ----------------------------------


def resource_texts() -> dict[str, str]:
    texts = {}
    for folder in ("templates", "static", "strings"):
        for item in (WEB / folder).iterdir():
            if item.is_file():  # static/fonts/ holds the bundled fonts (#385)
                texts[f"{folder}/{item.name}"] = item.read_text(encoding="utf-8")
    return texts


# --- nothing from outside ----------------------------------------------------------------


def test_no_page_loads_anything_from_outside() -> None:
    texts = resource_texts()
    assert {"templates/base.html", "static/app.js", "static/app.css"} <= set(texts)
    for name, text in texts.items():
        assert not EXTERNAL.search(text), name
    for script in (texts["static/app.js"], texts["static/player.js"]):
        for url in re.findall(r"[\"'`](/[^\"'`]*)", script):
            assert url.startswith(("/api/v1/", "/documents/", "/jobs/")), url
    templates = "".join(t for n, t in texts.items() if n.startswith("templates"))
    assert sorted(re.findall(r"<script[^>]*>", templates, re.IGNORECASE)) == sorted(
        [
            '<script id="strings" type="application/json">',  # data, not code (D-256)
            '<script src="/static/app.js" defer>',
            '<script src="/static/player.js" defer>',  # the listen page only (D-302)
            # before it, for a document with a Markdown formula to draw only (#2475)
            '<script src="/static/katex/katex.min.js" defer>',
            '<script id="player-data" type="application/json">',  # data, not code
        ]
    )
    assert " style=" not in "".join(texts.values())  # the CSP allows no inline styles
    assert re.search(r"<[^>]*\son[a-z]+=", templates) is None  # no inline handlers


def test_static_files_are_served(server: tuple[FastAPI, Any]) -> None:
    client = client_of(server)
    assert (
        client.get("/static/app.js")
        .headers["content-type"]
        .startswith(("text/javascript", "application/javascript"))
    )
    assert client.get("/static/app.css").headers["content-type"].startswith("text/css")
    assert client.get("/static/../server.py").status_code == 404


def test_the_check_table_shows_a_line_break_in_an_edit_as_the_report_does() -> None:
    """#118: an edit of a line-end hyphen quotes "↵" or "-↵", not an empty cell."""
    s = strings("en")
    edit = {"category": "characters", "status": "accepted", "spoken": True, "kind": "remove"}
    kept = pages._row({**edit, "original": "\n"}, {}, s)
    joined = pages._row({**edit, "original": "-\n"}, {}, s)
    running = pages._row({**edit, "original": "(Smith,\n2019)"}, {}, s)
    position = pages._row({**edit, "kind": "pause", "original": ""}, {}, s)
    assert (kept.printed, joined.printed, running.printed) == ("↵", "-↵", "(Smith, 2019)")
    assert kept.printed_is_text
    assert (position.printed, position.printed_is_text) == (s("check.position"), False)


def test_the_check_table_shows_an_invisible_character_as_the_report_does() -> None:
    """#207: a removed zero-width space or soft hyphen is named by its code point."""
    s = strings("de")
    edit = {"category": "characters", "status": "accepted", "spoken": True, "kind": "remove"}
    space = pages._row({**edit, "original": "\u200b"}, {}, s)
    hyphen = pages._row({**edit, "original": "\u00ad\n"}, {}, s)
    assert (space.printed, hyphen.printed) == ("\u27e8U+200B\u27e9", "\u27e8U+00AD\u27e9↵")


@pytest.mark.parametrize(
    ("language", "said"),
    [
        ("en", "read after the sentence with its mark (page iv)"),
        ("de", "nach dem Satz mit ihrem Zeichen vorgelesen (Seite iv)"),
    ],
)
def test_the_check_table_says_where_a_moved_footnote_is_read(language: str, said: str) -> None:
    """#213: a move row names the page of the mark it is read at, as printed, in the
    interface's language."""
    s = strings(language)
    to = {"block": 2, "start": 10, "end": 10, "page": 3, "printed_page": "iv"}
    edit = {"category": "footnotes", "status": "accepted", "spoken": True, "kind": "move",
            "original": "1 A note.", "said": "", "to": to}  # fmt: skip
    row = pages._row(edit, {}, s)
    assert (row.said, row.said_is_text, row.printed) == (said, False, "1 A note.")


GERMAN_NOTE = (
    Path(__file__).resolve().parents[1] / "corpus" / "markdown" / "sci2audio-beispiel-notiz.md"
)


def analysed_note(client: TestClient, doc: dict[str, Any], settings: dict[str, Any]) -> str:
    body = {"kind": "script", "document": doc["id"], "settings": settings}
    job = client.post("/api/v1/jobs", json=body).json()
    assert wait(client, job["id"])["state"] == "done"
    return client.get(f"/documents/{doc['id']}").text


def test_the_reports_notes_are_headed_as_the_reports(server: tuple[FastAPI, Any]) -> None:
    """#1512: the notes are the report's own English words, and the German page says so."""
    client = client_of(server)
    doc = upload(client, "Ein Café für die Gäste.\n".encode("windows-1252"), "notiz.txt")
    page = analysed_note(client, doc, {})
    assert "<p>Notes from the report:</p>" in page
    assert "is not saved as UTF-8" in page
    client.cookies.set("sci2audio-language", "de")
    german = client.get(f"/documents/{doc['id']}").text
    assert "<p>Hinweise aus dem Bericht (auf Englisch):</p>" in german


def shown_of(page: str) -> dict[str, Any]:
    found = re.search(r'data-shown="([^"]*)"', page)
    assert found
    return json.loads(html.unescape(found[1]))


def test_the_language_of_the_text_is_chosen_on_the_check_form(
    server: tuple[FastAPI, Any],
) -> None:
    """#212 (D-521, D-522): automatic by default; English, German or the report's own tag;
    the notices follow it; the page keeps the choice for this document's jobs."""
    client = client_of(server)
    doc = upload(client, GERMAN_NOTE.read_bytes(), "notiz.md")
    page = analysed_note(client, doc, {})
    assert re.search(r'<select id="language" name="language" aria-describedby="text-language '
                     r'language-hint">', page)  # fmt: skip
    assert (
        '<option value="" selected>Automatic: as the file states, else guessed from the text'
        in (page)
    )
    assert '<option value="en">English</option><option value="de">German</option>' in page
    assert "Language of the text: German (as the file states)." in page
    assert "Eine Tabelle wird übersprungen." in page
    assert "Fußnote 1." in page
    assert shown_of(page)["language"] == ""
    page = analysed_note(client, doc, {"language": "en"})
    assert '<option value="en" selected>English</option>' in page
    assert "A table is skipped." in page
    assert "Eine Tabelle wird übersprungen." not in page
    assert shown_of(page)["language"] == "en"
    page = analysed_note(client, doc, {"language": "en-GB"})
    assert '<option value="en-GB" selected>en-GB (your setting)</option>' in page
    assert shown_of(page)["language"] == "en-GB"
    client.cookies.set("sci2audio-language", "de")
    page = client.get(f"/documents/{doc['id']}").text
    assert '<label for="language">Sprache des Textes</label>' in page
    assert '<option value="de">Deutsch</option>' in page
    assert "en-GB (Ihre Einstellung)" in page


def test_the_language_choice_is_not_saved_with_the_settings(server: tuple[FastAPI, Any]) -> None:
    client = client_of(server)
    doc = upload(client, GERMAN_NOTE.read_bytes(), "notiz.md")
    analysed_note(client, doc, {"language": "en"})
    assert client.get("/api/v1/settings").json()["settings"]["language"] == ""
    other = analysed(client)  # the next document starts automatic
    assert shown_of(client.get(f"/documents/{other['id']}").text)["language"] == ""


# ---- the text-step plugins an analysis ran with (#668) ----------------------------------


def plugin_client(tmp_path: Path) -> tuple[TestClient, Any]:
    from web_helpers import make_config, plugin_steps

    from sci2audio.app import JobRunner
    from sci2audio.web import create_app

    config = make_config(tmp_path)
    app = create_app(config, runner=JobRunner(plugin_steps()))
    client = browser(app, config)
    client.headers["Origin"] = ORIGIN
    return client, config


def analysed_salt(client: TestClient) -> str:
    from pdf_maker import Text, make_pdf
    from web_helpers import AMPERSAND_TEXT

    doc = upload(client, make_pdf([Text(AMPERSAND_TEXT, 72, 100, size=11)]), "salt.pdf")
    body = {"kind": "script", "document": doc["id"], "settings": {}}
    job = client.post("/api/v1/jobs", json=body).json()
    assert wait(client, job["id"])["state"] == "done"
    return str(doc["id"])


def test_the_document_page_lists_the_plugins_that_ran(tmp_path: Path) -> None:
    client, _ = plugin_client(tmp_path)
    page = client.get(f"/documents/{analysed_salt(client)}").text
    assert 'id="plugins"' in page
    listed = page[page.index('id="plugins"') :].split("</div></div>", 1)[0]
    assert "ampersand-and" in listed
    assert "sci2audio-example 0.1" in listed
    assert "switched off" not in listed


def test_the_document_page_says_when_plugins_were_off(
    tmp_path: Path, server: tuple[FastAPI, Any]
) -> None:
    client, config = plugin_client(tmp_path)
    doc = analysed_salt(client)
    report_file = next((config.work_root / doc).rglob("*.report.json"))
    data = json.loads(report_file.read_text(encoding="utf-8"))
    data.pop("plugins")
    data["settings"]["plugins"] = False  # as `sci2audio script --no-plugins` writes it
    report_file.write_text(json.dumps(data), encoding="utf-8")
    page = client.get(f"/documents/{doc}").text
    assert "Text-step plugins were switched off for this analysis." in page
    assert "ampersand-and" not in page[page.index('id="plugins"') :].split("</div></div>", 1)[0]
    plain = client_of(server)  # no plugin installed: no plugin callout at all
    assert 'id="plugins"' not in plain.get(f"/documents/{analysed(plain)['id']}").text


# ---- the check form's switch to run without the text-step plugins (#688) ----------------


def analysed_salt_with(client: TestClient, settings: dict[str, Any]) -> tuple[str, Any]:
    """A document whose text the example plugin changes, analysed with `settings`."""
    from pdf_maker import Text, make_pdf
    from web_helpers import AMPERSAND_TEXT

    doc = upload(client, make_pdf([Text(AMPERSAND_TEXT, 72, 100, size=11)]), "salt.pdf")
    body = {"kind": "script", "document": doc["id"], "settings": settings}
    job = client.post("/api/v1/jobs", json=body).json()
    assert wait(client, job["id"])["state"] == "done"
    return str(doc["id"]), job


def switch_of(page: str) -> str:
    found = re.search(r'<input[^>]*id="no-plugins"[^>]*>', page)
    assert found, "no plugin switch on the check form"
    return found[0]


def test_the_plugin_switch_shows_only_while_a_plugin_is_loaded(
    tmp_path: Path, server: tuple[FastAPI, Any]
) -> None:
    """Ruled at triage (26 Nov 2026): no plugin loaded, no switch; off by default."""
    client, _ = plugin_client(tmp_path)
    doc, _ = analysed_salt_with(client, {})
    page = client.get(f"/documents/{doc}").text
    switch = switch_of(page)
    assert 'role="switch"' in switch
    assert "checked" not in switch
    assert '<label for="no-plugins">Run without text-step plugins</label>' in page
    assert shown_of(page)["plugins"] is True
    client.cookies.set("sci2audio-language", "de")
    german = client.get(f"/documents/{doc}").text
    assert '<label for="no-plugins">Ohne Textschritt-Plugins ausführen</label>' in german
    plain = client_of(server)
    page = plain.get(f"/documents/{analysed(plain)['id']}").text
    assert 'id="no-plugins"' not in page
    assert "plugins" not in shown_of(page)  # its jobs send what they sent before


def test_with_the_switch_on_the_analysis_runs_the_built_in_steps_only(tmp_path: Path) -> None:
    from sci2audio.app.report import PLUGINS_OFF

    client, config = plugin_client(tmp_path)
    doc, job = analysed_salt_with(client, {"plugins": False})
    assert job["settings"]["plugins"] is False  # what Resume and Make again send back
    report_file = next((config.work_root / doc).rglob("*.report.json"))
    data = json.loads(report_file.read_text(encoding="utf-8"))
    assert data["settings"]["plugins"] is False
    assert not data.get("plugins")
    assert "ampersand-and" not in report_file.read_text(encoding="utf-8")
    markdown = report_file.with_name(report_file.name.replace(".json", ".md"))
    assert PLUGINS_OFF in markdown.read_text(encoding="utf-8")
    page = client.get(f"/documents/{doc}").text
    assert "Text-step plugins were switched off for this analysis." in page
    assert " checked" in switch_of(page)  # the page keeps this document's choice
    assert shown_of(page)["plugins"] is False


def test_with_the_switch_off_the_job_runs_as_before(tmp_path: Path) -> None:
    """Off sends `plugins: true`, which reads and writes exactly as leaving it out."""
    client, config = plugin_client(tmp_path)
    reports = []
    for settings in ({}, {"plugins": True}):
        doc, job = analysed_salt_with(client, settings)
        assert "plugins" not in job["settings"]
        report_file = next((config.work_root / doc).rglob("*.report.json"))
        data = json.loads(report_file.read_text(encoding="utf-8"))
        assert "plugins" not in data["settings"]
        assert [p["step"] for p in data["plugins"]] == ["ampersand-and"]
        markdown = report_file.with_name(report_file.name.replace(".json", ".md"))
        reports.append(markdown.read_text(encoding="utf-8"))
    assert reports[0] == reports[1]


def test_the_plugin_switch_is_not_carried_over_to_another_document(tmp_path: Path) -> None:
    """Like the text's language (D-521) it belongs to this document's jobs only."""
    client, _ = plugin_client(tmp_path)
    analysed_salt_with(client, {"plugins": False})
    assert "plugins" not in client.get("/api/v1/settings").json()["settings"]
    other, _ = analysed_salt_with(client, {})
    page = client.get(f"/documents/{other}").text
    assert "checked" not in switch_of(page)
    assert shown_of(page)["plugins"] is True
    assert "ampersand-and" in page[page.index('id="plugins"') :]
