"""The acronyms on the pages (#1706, spec on #346, decisions 14 and 19): Prepare's "Acronyms"
switch with its explanation, how often the full term is said and where that is counted,
and the line that opens the terms the paper defines; the Listen page's glossary panel and
the marks over each printed short form its tooltip hangs on. The browser tests in
`tests/browser/test_acronyms.py` drive the same pages."""

from __future__ import annotations

import html
import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from test_web_player import readalong, record, server, work_of
from web_helpers import events, offline, upload, wait  # noqa: F401

from sci2audio import __version__
from sci2audio.core import Section
from sci2audio.testing.documents import make_document
from sci2audio.textprep import DefinedAt, Glossary, GlossaryTerm, TermUse, UseHeard
from sci2audio.web.player import build_view

pytestmark = pytest.mark.usefixtures("offline")

PAPER = (
    "# Learning\n\n"
    "We train a Multi-Layer Perceptron (MLP) on the data. The MLP has two layers.\n\n"
    "# Results\n\n"
    "The MLP works well. Every MLP we tried was fast.\n"
)
NO_DEFINITION = "# Learning\n\nThe MLP works well. It has two layers.\n"
EXPLAINED = (
    "The voice says the full term the first time in each chapter and the short form after "
    "that. The text shows what is printed."
)


def analysed(client: Any, text: str = PAPER, settings: dict[str, Any] | None = None) -> str:
    doc = upload(client, text.encode("utf-8"), "paper.md")
    body = {"kind": "script", "document": doc["id"], "settings": settings or {}}
    job = client.post("/api/v1/jobs", json=body).json()
    assert wait(client, job["id"])["state"] == "done"
    return str(doc["id"])


def made(client: Any, text: str = PAPER, settings: dict[str, Any] | None = None) -> str:
    """The document analysed, then its audiobook made, as Prepare does."""
    doc = analysed(client, text, settings)
    body = {"kind": "audio", "document": doc, "settings": settings or {}}
    job = client.post("/api/v1/jobs", json=body).json()
    final = json.loads(events(client, job["id"])[-1][1])
    assert final["state"] == "done", final
    return doc


def words(markup: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def part(page: str, start: str, end: str) -> str:
    assert start in page, start
    return page.split(start, 1)[1].split(end, 1)[0]


def shown_of(page: str) -> dict[str, Any]:
    found = re.search(r'data-shown="([^"]*)"', page)
    assert found
    return dict(json.loads(html.unescape(found[1])))


# ---- Prepare ------------------------------------------------------------------------------


def test_prepare_explains_the_switch_and_offers_the_terms_the_paper_defines(
    tmp_path: Path,
) -> None:
    client, _config = server(tmp_path)
    page = client.get(f"/documents/{analysed(client)}").text
    row = part(page, 'id="category-acronyms"', "</li>")
    assert '<p class="hint" id="acronyms-explained"' in row
    assert EXPLAINED in html.unescape(row)
    # how often the full term is said: 1 to 5, the first time by default
    assert '<select id="acronym-full-uses" name="acronym_full_uses"' in row
    assert '<option value="1" selected>the first time</option>' in row
    assert '<option value="2">the first 2 times</option>' in row
    assert '<option value="5">the first 5 times</option>' in row
    assert '<option value="6"' not in row
    # where those times are counted: in each chapter by default
    assert re.search(
        r'id="acronym-scope-chapter" name="acronym-scope" value="chapter" checked', row
    )
    assert re.search(r'id="acronym-scope-audiobook" name="acronym-scope" value="audiobook">', row)
    # the line that opens the terms
    review = part(row, '<details class="acronym-review" id="acronym-review">', "</details>")
    summary = part(review, "<summary>", "</summary>")
    assert words(summary) == "1 abbreviation found · Review"
    assert words(part(review, "</summary>", "</dl>")) == (
        "MLP Multi-Layer Perceptron Defined on page 1 · Learning"
    )
    assert '<dt lang="en">MLP</dt>' in review
    # the defaults are not named in the controls the report is compared with
    assert "acronym_full_uses" not in shown_of(page)


def test_a_paper_with_no_definition_has_the_settings_and_no_review_line(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    page = client.get(f"/documents/{analysed(client, NO_DEFINITION)}").text
    assert 'id="acronym-full-uses"' in page
    assert 'id="acronym-review"' not in page
    assert "abbreviation found" not in page
    assert "abbreviations found" not in page


def test_an_analysis_before_the_glossary_shows_no_review_line(tmp_path: Path) -> None:
    """A working folder of an analysis made before #1705 holds no glossary, and one this
    version cannot read is the same: the page draws no line rather than fail."""
    client, config = server(tmp_path)
    doc = analysed(client)
    glossary = work_of(config, doc) / "glossary.json"
    glossary.write_text("{not json", encoding="utf-8")
    page = client.get(f"/documents/{doc}").text
    assert 'id="acronym-full-uses"' in page
    assert 'id="acronym-review"' not in page
    glossary.unlink()
    assert 'id="acronym-review"' not in client.get(f"/documents/{doc}").text


def test_the_acronym_settings_reach_the_script_and_start_the_controls(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    chosen = {"acronym_full_uses": 3, "acronym_scope": "audiobook"}
    doc = analysed(client, settings=chosen)
    report = client.get(f"/api/v1/documents/{doc}/report").json()
    assert {name: report["settings"][name] for name in chosen} == chosen
    # three hearings over the audiobook: the definition and the next two uses
    glossary = json.loads((work_of(config, doc) / "glossary.json").read_text(encoding="utf-8"))
    heard = [use["heard"] for use in glossary["terms"][0]["uses"]]
    assert heard == ["introduced", "full", "full", "short"]
    page = client.get(f"/documents/{doc}").text
    assert '<option value="3" selected>the first 3 times</option>' in page
    assert '<option value="1">the first time</option>' in page
    assert re.search(r'value="audiobook" checked', page)
    assert not re.search(r'value="chapter" checked', page)
    explained = part(page, 'id="acronyms-explained"', "</p>")
    assert words(explained.split(">", 1)[1]) == (
        "The voice says the full term the first 3 times in the audiobook and the short form "
        "after that. The text shows what is printed."
    )
    # every choice's explanation, for the page to show while the person chooses
    texts = json.loads(html.unescape(part(explained, 'data-texts="', '"')))
    assert sorted(texts) == sorted(
        f"{n} {s}" for n in range(1, 6) for s in ("chapter", "audiobook")
    )
    assert texts["1 chapter"] == EXPLAINED
    assert shown_of(page) == {
        "switched_off": ["footnote-texts"],
        "chapters": [0, 1],
        "language": "",
        **chosen,
    }


def test_the_acronym_settings_reach_the_audio_job(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    doc = made(client, settings={"acronym_full_uses": 2, "acronym_scope": "chapter"})
    data = json.loads((work_of(config, doc) / "audio.json").read_text(encoding="utf-8"))
    assert data["settings"]["acronym_full_uses"] == 2


def test_prepare_in_german(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    client.cookies.set("sci2audio-language", "de")
    page = client.get(f"/documents/{analysed(client)}").text
    row = part(page, 'id="category-acronyms"', "</li>")
    assert (
        "Die Stimme sagt den vollen Begriff beim ersten Mal in jedem Kapitel und danach die "
        "Kurzform. Der Text zeigt, was gedruckt ist."
    ) in html.unescape(row)
    assert '<option value="1" selected>beim ersten Mal</option>' in row
    assert '<option value="4">die ersten 4 Male</option>' in row
    assert words(part(row, "<summary>", "</summary>")) == "1 Abkürzung gefunden · Prüfen"
    assert "Definiert auf Seite 1 · Learning" in words(row)


# ---- Listen -------------------------------------------------------------------------------


def test_listen_lists_the_glossary_and_marks_each_printed_short_form(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    doc = made(client)
    page = client.get(f"/documents/{doc}/listen").text
    # in the Changes tab, below the changes: the panel's tabs stay on one line (#889, #1000)
    changes = part(page, 'id="panel-changes"', 'id="panel-outline"')
    assert '<section class="glossary" id="glossary" aria-labelledby="glossary-heading"' in changes
    panel = part(changes, 'id="glossary"', "</section>")
    assert '<dl class="glossary-list"' in panel
    entry = part(panel, 'id="glossary-term-0"', "</div>")
    assert words(entry.split(">", 1)[1]) == (
        "MLP Multi-Layer Perceptron Defined on page 1 · Learning"
    )
    text = part(page, '<div id="text"', "</article>")
    # every printed MLP: the definition, the uses kept short and the one said in full
    marks = re.findall(r'<span class="term" data-term="0">(.*?)</span>', text)
    assert len(marks) == 4, marks
    # the use said in full keeps its mark of what was said; the term's tooltip replaces the
    # title, which would show beside it
    assert '<span class="term" data-term="0"><span class="said">MLP</span>' in text
    assert '<span class="term" data-term="0">MLP</span>' in text
    # for screen readers, as before, its frame in the interface's language (#2460)
    assert (
        '<span lang="en">(read as “</span>Multi-Layer Perceptron<span lang="en">”)</span>' in text
    )


def test_listen_says_when_the_paper_defines_nothing(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    doc = made(client, NO_DEFINITION)
    page = client.get(f"/documents/{doc}/listen").text
    panel = part(page, 'id="glossary"', "</section>")
    assert "This text defines no abbreviations." in panel
    assert 'class="glossary-list"' not in panel
    assert 'class="term"' not in page


def test_listen_builds_its_glossary_from_the_audiobook_not_the_last_analysis(
    tmp_path: Path,
) -> None:
    """An audiobook made without an analysis of this version (by the command line, or before
    #1705) has its glossary too; one the last analysis wrote is not the audiobook's (#444)."""
    client, config = server(tmp_path)
    doc = made(client)
    (work_of(config, doc) / "glossary.json").unlink()
    page = client.get(f"/documents/{doc}/listen").text
    panel = part(page, 'id="glossary"', "</section>")
    assert "Multi-Layer Perceptron" in panel
    assert len(re.findall(r'<span class="term" data-term="0">', page)) == 4


def test_open_list_folder_creates_only_an_empty_list_on_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, config = server(tmp_path)
    path = config.config_file.with_name("abbreviations.toml")
    doc = analysed(client, NO_DEFINITION)
    page = client.get(f"/documents/{doc}").text
    assert "Open folder" in page
    assert not path.exists()
    opened: list[Path] = []
    monkeypatch.setattr("sci2audio.web.api.open_config_folder", opened.append)
    for existing in (None, "version=1\n# my own notes\n"):
        if existing:
            path.write_text(existing, encoding="utf-8")
        response = client.post("/api/v1/abbreviations/folder", json={})
        assert response.status_code == 204
        assert path.read_text(encoding="utf-8") == (existing or "version = 1\n")
    assert opened == [path.parent, path.parent]

    def unavailable(folder: Path) -> None:
        raise OSError("no desktop")

    monkeypatch.setattr("sci2audio.web.api.open_config_folder", unavailable)
    assert client.post("/api/v1/abbreviations/folder", json={}).status_code == 500
    assert path.read_text(encoding="utf-8") == "version=1\n# my own notes\n"


def test_invalid_list_can_be_corrected_or_skipped_for_one_analysis(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    path = config.config_file.with_name("abbreviations.toml")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("version = 777", encoding="utf-8")
    doc = upload(client, PAPER.encode(), "paper.md")["id"]
    body = {"kind": "script", "document": doc}
    assert client.post("/api/v1/jobs", json=body).status_code == 422
    page = client.get(f"/documents/{doc}").text
    assert "abbreviations.toml" in page
    assert "expected version = 1" in page
    job = client.post("/api/v1/jobs", json={**body, "ignore_personal": True}).json()
    assert wait(client, job["id"])["state"] == "done"
    assert client.post("/api/v1/jobs", json=body).status_code == 422
    assert path.read_text(encoding="utf-8") == "version = 777"


def test_listen_keeps_the_personal_meaning_from_the_audio_job(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    path = config.config_file.with_name("abbreviations.toml")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        'version=1\n[[entry]]\nlanguage="en"\nshort="MLP"\nmeaning="my local phrase"\n',
        encoding="utf-8",
    )
    doc = made(client, NO_DEFINITION)
    path.write_text("version=1\n", encoding="utf-8")
    panel = part(client.get(f"/documents/{doc}/listen").text, 'id="glossary"', "</section>")
    assert "my local phrase" in panel
    assert "My list" in panel


def test_listen_in_german(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    doc = made(client)
    client.cookies.set("sci2audio-language", "de")
    page = client.get(f"/documents/{doc}/listen").text
    assert '<h2 id="glossary-heading">Glossar</h2>' in page
    assert "Definiert auf Seite 1 · Learning" in words(part(page, 'id="glossary"', "</dl>"))


# ---- the marks, from hand-made data -------------------------------------------------------

FIRST = "A Multi-Layer Perceptron (MLP) is ours. The MLP works."
SECOND = "The MLP is old. MLPs are new."


def two_chapters() -> Any:
    return make_document(
        [("heading", "1 One"), ("paragraph", FIRST), ("heading", "2 Two"), ("paragraph", SECOND)],
        sections=(Section("1 One", 1, 0, 2), Section("2 Two", 1, 2, 4)),
        pages={2: 3, 3: 3},
    )


def use(block: int, text: str, form: str, nth: int = 0) -> TermUse:
    start = -1
    for _ in range(nth + 1):
        start = text.index(form, start + 1)
    return TermUse(block, start, start + len(form), form, None, UseHeard.SHORT)


def glossary(*uses: TermUse) -> Glossary:
    term = GlossaryTerm(
        short="MLP",
        long="Multi-Layer Perceptron",
        long_as_printed="Multi-Layer Perceptron",
        plural="Multi-Layer Perceptrons",
        source="paper",
        say="voice",
        defined_at=DefinedAt(1, 2, 30, 1, ""),
        uses=uses,
    )
    return Glossary("en", (term,))


def term_parts(view: Any) -> list[tuple[str, str, int | None]]:
    return [
        (part.text, part.mark, part.term)
        for chapter in view.chapters
        for block in chapter.blocks
        for piece in block.pieces
        for part in piece.parts
        if part.term is not None
    ]


def view_of(found: Glossary | None) -> Any:
    data = readalong(
        [(0, 0, 5), (1, 0, len(FIRST)), (2, 0, 5), (3, 0, len(SECOND))],
        chapters=(("One", 0), ("Two", 2)),
        chapter_of=(0, 0, 1, 1),
    )
    return build_view(two_chapters(), record(chunks=4, made_with=__version__), data, glossary=found)


def test_each_printed_use_is_marked_with_its_term() -> None:
    found = glossary(
        use(1, FIRST, "MLP"), use(1, FIRST, "MLP", 1), use(3, SECOND, "MLP"), use(3, SECOND, "MLPs")
    )
    assert term_parts(view_of(found)) == [
        (" (MLP)", "said", 0),  # the bridge said for the bracket holds the short form
        ("MLP", "", 0),  # kept short
        ("MLP", "said", 0),  # the first in its chapter, said in full
        ("MLPs", "", 0),
    ]


def test_a_use_not_printed_where_the_glossary_says_is_not_marked() -> None:
    """A glossary written for another state of the file marks nothing it does not fit."""
    moved = TermUse(3, 0, 3, "MLP", None, UseHeard.SHORT)  # "The" is printed there
    assert (
        term_parts(view_of(glossary(moved, TermUse(99, 0, 3, "MLP", None, UseHeard.SHORT)))) == []
    )


def test_without_a_glossary_given_the_view_builds_it_from_its_run() -> None:
    assert term_parts(view_of(None)) == [
        (" (MLP)", "said", 0),
        ("MLP", "", 0),
        ("MLP", "said", 0),
        ("MLPs", "", 0),
    ]
    [row] = view_of(None).glossary
    assert (row.short, row.long, row.page, row.chapter) == (
        "MLP",
        "Multi-Layer Perceptron",
        "1",
        "1 One",
    )


def test_the_panel_names_where_each_term_is_defined() -> None:
    found = glossary(use(1, FIRST, "MLP"))
    [row] = view_of(found).glossary
    assert (row.short, row.long, row.page, row.chapter) == (
        "MLP",
        "Multi-Layer Perceptron",
        "1",
        "1 One",
    )
    elsewhere = Glossary("en", (replace(found.terms[0], defined_at=DefinedAt(3, 0, 3, None, "")),))
    [row] = view_of(elsewhere).glossary
    assert (row.page, row.chapter) == ("", "2 Two")


def test_document_rules_change_preview_but_not_existing_audio(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    doc = made(client)
    url = f"/api/v1/documents/{doc}/abbreviation"
    row = {
        "language": "en",
        "short": "MLP",
        "fields": {"meaning": "my local phrase", "full": "always"},
    }
    assert client.put(url, json=row).status_code == 204
    path = work_of(config, doc) / "glossary-overrides.json"
    before = path.read_bytes()
    for bad in [{"say": "guess"}, {"meaning": ""}, {"full": "sometimes"}, {"path": "file"}]:
        assert client.put(url, json={**row, "fields": bad}).status_code == 422
        assert path.read_bytes() == before
    job = client.post(
        "/api/v1/jobs", json={"kind": "script", "document": doc, "settings": {}}
    ).json()
    assert wait(client, job["id"])["state"] == "done"
    page = client.get(f"/documents/{doc}").text
    assert 'id="glossary-pending"' in page
    assert "my local phrase" in part(page, 'id="acronym-review"', "</details>")
    assert "my local phrase" not in part(
        client.get(f"/documents/{doc}/listen").text, 'id="glossary"', "</section>"
    )
    assert client.put(url, json={**row, "fields": {}}).status_code == 204
    assert json.loads(path.read_text())["entries"] == []
