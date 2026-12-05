"""Captures saved as files from the Captures page (#399, ADR-008 2.1 item 7, D-850):
Markdown, RIS and CSV through `app.capture_export`, each into a folder the person types,
never over a file without their yes; the Library title, the PDF page where the sentence
starts, reading order by where the sentence is found, German headings, and the refusals
for a folder that is not there, can't be written or fills up."""

from __future__ import annotations

import csv
import errno
import io
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from audio_fakes import FakeVoice
from epub_maker import make_epub
from pdf_maker import Text, make_pdf
from test_epub_page_markers_golden import BACK as EPUB_BACK
from test_epub_page_markers_golden import CHAPTER, FRONT
from test_web_captures_api import capture, file_of, page_data, sentences
from test_web_captures_page import page
from test_web_player import make, work_of
from web_helpers import (
    ORIGIN,
    FakeClock,
    anonymous,
    browser,
    make_config,
    offline,  # noqa: F401 - fixture
    pdf_bytes,
    program,
)

from sci2audio.app import capture_export
from sci2audio.app.captures import CAPTURES
from sci2audio.app.placing import finder
from sci2audio.core import Anchor
from sci2audio.web import create_app, exports, window
from sci2audio.web.audiobook import Audiobooks
from sci2audio.web.i18n import strings
from sci2audio.web.player import load_document

pytestmark = pytest.mark.usefixtures("offline")

URL = "/api/v1/captures/export"


def two_pages() -> bytes:
    return make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("Sleep came late on the first night.", 72, 100, size=11),
        ],
        [
            Text("Methods", 72, 80, size=14),
            Text("We measured reaction times twice.", 72, 100, size=11),
        ],
    )


@pytest.fixture
def studied(tmp_path: Path) -> dict[str, Any]:
    """Two documents: a PDF of two pages with a quote on page 2 set first, then a mark and
    a note on page 1 (stored out of reading order); a second PDF with a quote."""
    voice = FakeVoice()
    config = make_config(tmp_path)
    app = create_app(config, voice=lambda models_dir: voice.source(), clock=FakeClock())
    client = program(app, config)
    doc = make(client, two_pages(), "sleep.pdf")["doc"]["id"]
    data = page_data(client, doc)
    # each chapter's last sentence: the one after its heading
    on_one, on_two = (
        [n for n in sentences(data) if data["chunks"][n][2] == chapter][-1] for chapter in (0, 1)
    )
    quote = capture(client, doc, "quote", on_two, data["audiobook"])
    mark = capture(client, doc, "mark", on_one, data["audiobook"])
    note = capture(client, doc, "note", on_one, data["audiobook"], "=1+1, ask Sam.")
    assert "twice" in quote["sentence"]
    assert "first night" in mark["sentence"]
    ids = {"quote": quote["id"], "mark": mark["id"], "note": note["id"]}
    other = make(client, pdf_bytes("Work came early. Rest came never."), "other.pdf")["doc"]["id"]
    other_data = page_data(client, other)
    capture(client, other, "quote", sentences(other_data)[1], other_data["audiobook"])
    folder = tmp_path / "exports"
    folder.mkdir()
    return {
        "app": app,
        "client": client,
        "config": config,
        "doc": doc,
        "other": other,
        "ids": ids,
        "work": work_of(config, doc),
        "folder": folder,
    }


def export(client: Any, folder: Path | str, form: str, status: int = 201, **more: Any) -> Any:
    body = {"format": form, "folder": str(folder), **more}
    answer = client.post(URL, json=body)
    assert answer.status_code == status, answer.text
    return answer.json()


def sentence_of(work: Path, capture_id: str) -> str:
    found = next(c for c in file_of(work)["captures"] if c["id"] == capture_id)
    text: str = found["anchor"]["text"]
    return text


def rows_of(path: Path) -> list[list[str]]:
    data = path.read_bytes()
    assert data.startswith(b"\xef\xbb\xbf")  # Excel reads umlauts only with the mark
    return list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline="")))


def test_the_csv_holds_every_capture_in_reading_order_with_its_page_and_title(
    studied: dict[str, Any],
) -> None:
    client, folder, work, ids = (studied[k] for k in ("client", "folder", "work", "ids"))
    saved = export(client, folder, "csv")
    assert saved == {
        "file": "Captures.csv",
        "folder": str(folder),
        "path": str(folder / "Captures.csv"),
        "count": 4,
    }
    first, second = sentence_of(work, ids["mark"]), sentence_of(work, ids["quote"])
    header, *rows = rows_of(folder / "Captures.csv")
    assert header == ["document", "type", "page", "sentence", "text"]
    # the documents in the Library's order, as the page lists them
    listed = [g.one(tag="h2").text for g in page(client).all("capture-group")]
    assert listed == list(dict.fromkeys(row[0] for row in rows))
    # in each, by where the sentence is found, and on one sentence in the dock's order
    # (note, quote, mark); a formula start is guarded
    assert [row for row in rows if row[0] == "sleep.pdf"] == [
        ["sleep.pdf", "note", "1", first, "'=1+1, ask Sam."],
        ["sleep.pdf", "mark", "1", first, ""],
        ["sleep.pdf", "quote", "2", second, ""],
    ]
    assert [row[:3] for row in rows if row[0] == "other.pdf"] == [["other.pdf", "quote", "1"]]
    # the export writes into the chosen folder only, and changes no captures file
    assert sorted(p.name for p in folder.iterdir()) == ["Captures.csv"]
    assert [c["id"] for c in file_of(work)["captures"]] == [ids["quote"], ids["mark"], ids["note"]]


def test_markdown_and_ris_hold_the_sentences_verbatim(studied: dict[str, Any]) -> None:
    client, folder, work, ids = (studied[k] for k in ("client", "folder", "work", "ids"))
    doc = studied["doc"]
    export(client, folder, "md", document=doc)
    export(client, folder, "ris", document=doc)
    first, second = sentence_of(work, ids["mark"]), sentence_of(work, ids["quote"])
    markdown = (folder / "sleep.pdf.md").read_text(encoding="utf-8")
    assert markdown == (
        f"# sleep.pdf\n\n## Note · p. 1\n\n> {first}\n\n=1+1, ask Sam.\n\n"
        f"## Mark · p. 1\n\n> {first}\n\n## Quote · p. 2\n\n> {second}\n"
    )
    ris = (folder / "sleep.pdf.ris").read_bytes().decode("utf-8")
    # a PDF's date is the file's, not one the document states: no PY
    assert ris == (
        "TY  - GEN\r\nTI  - sleep.pdf\r\n"
        f"N1  - Note · p. 1\r\n {first}\r\n \r\n =1+1, ask Sam.\r\n"
        f"N1  - Mark · p. 1\r\n {first}\r\n"
        f"N1  - Quote · p. 2\r\n {second}\r\nER  - \r\n"
    )
    export(client, folder, "ris")
    assert (folder / "Captures.ris").read_text(encoding="utf-8").count("TY  - GEN") == 2


def test_the_filters_choose_what_is_saved_and_one_document_names_the_file(
    studied: dict[str, Any],
) -> None:
    client, folder, other = studied["client"], studied["folder"], studied["other"]
    quotes = export(client, folder, "csv", type="quote")
    assert quotes["count"] == 2
    assert {row[1] for row in rows_of(folder / "Captures.csv")[1:]} == {"quote"}
    one = export(client, folder, "md", document=other)
    assert (one["file"], one["count"]) == ("other.pdf.md", 1)
    assert (folder / "other.pdf.md").read_text(encoding="utf-8").startswith("# other.pdf\n")
    none = export(client, folder, "ris", 422, document=other, type="mark")
    assert none["error"] == "export-empty"
    assert not (folder / "other.pdf.ris").exists()
    unknown = export(client, folder, "ris", 404, document="f" * 16)
    assert unknown["error"] == "not-found"
    refused = client.post(URL, json={"format": "apkg", "folder": str(folder)})
    assert refused.status_code == 422  # no .apkg: the Anki file is text (#1692)


COPY = "/api/v1/captures/markdown"


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_text_to_copy_is_what_the_markdown_file_holds(
    studied: dict[str, Any], language: str
) -> None:
    """#1048: Copy puts the Markdown export's own text on the clipboard: the same filters,
    order and headings in the page's language, built by `markdown_text`, read and never
    written."""
    client, folder, app = studied["client"], studied["folder"], studied["app"]
    client.cookies.set("sci2audio-language", language)
    state = app.state.sci2audio
    s = strings(language)
    for filters in ({}, {"type": "quote"}, {"document": studied["doc"]}):
        answer = client.get(COPY, params=filters)
        assert answer.status_code == 200, answer.text
        copied = answer.json()
        books = Audiobooks(state)  # the lookup the request made
        documents = exports.exported(
            state, books, filters.get("type", "all"), filters.get("document", "")
        )
        assert copied["text"] == capture_export.markdown_text(documents, exports.labels(s))
        saved = export(
            client,
            folder,
            "md",
            overwrite=True,
            file=f"{exports.stem(s, documents, 'document' in filters)}.md",
            **filters,
        )
        assert (folder / saved["file"]).read_text(encoding="utf-8") == copied["text"]
        assert copied["count"] == saved["count"]
    assert client.get(COPY).json()["count"] == 4
    assert client.get(COPY, params={"type": "quote"}).json()["count"] == 2


def test_the_text_to_copy_is_refused_when_nothing_is_shown(studied: dict[str, Any]) -> None:
    client, other = studied["client"], studied["other"]
    none = client.get(COPY, params={"document": other, "type": "mark"})
    assert (none.status_code, none.json()["error"]) == (422, "export-empty")
    unknown = client.get(COPY, params={"document": "f" * 16})
    assert (unknown.status_code, unknown.json()["error"]) == (404, "not-found")
    wrong = client.get(COPY, params={"type": "anki"})
    assert wrong.status_code == 422


def test_german_headings_and_file_name(studied: dict[str, Any]) -> None:
    client, folder = studied["client"], studied["folder"]
    client.cookies.set("sci2audio-language", "de")
    saved = export(client, folder, "md")
    assert saved["file"] == "Fundstücke.md"
    markdown = (folder / "Fundstücke.md").read_text(encoding="utf-8")
    assert "## Notiz · S. 1\n" in markdown
    assert "## Marke · S. 1\n" in markdown
    assert "## Zitat · S. 2\n" in markdown
    # the CSV's type column is data, the same in every language
    export(client, folder, "csv")
    assert {row[1] for row in rows_of(folder / "Fundstücke.csv")[1:]} == {"note", "mark", "quote"}


def test_a_file_there_is_replaced_only_on_a_yes(studied: dict[str, Any]) -> None:
    client, folder = studied["client"], studied["folder"]
    target = folder / "Captures.ris"
    target.write_bytes(b"mine")
    asked = export(client, folder, "ris", 409)
    assert asked["error"] == "export-exists"
    assert (asked["file"], asked["folder"]) == ("Captures.ris", str(folder))
    assert target.read_bytes() == b"mine"
    assert sorted(p.name for p in folder.iterdir()) == ["Captures.ris"]  # no partial file
    # a yes replaces only the file the answer named: without it, or for another file
    # (the filters or the folder changed since), the person is asked again
    for named in ("", "Captures.md", "other.pdf.ris"):
        again = export(client, folder, "ris", 409, overwrite=True, file=named)
        assert (again["error"], again["file"]) == ("export-exists", "Captures.ris")
        assert target.read_bytes() == b"mine"
    one = folder / "other.pdf.ris"
    one.write_bytes(b"also mine")
    other = studied["other"]
    yes_for_all = export(client, folder, "ris", 409, overwrite=True, file="Captures.ris",
                         document=other)  # fmt: skip
    assert yes_for_all["file"] == "other.pdf.ris"
    assert one.read_bytes() == b"also mine"
    export(client, folder, "ris", overwrite=True, file="Captures.ris")
    assert target.read_bytes().startswith(b"TY  - GEN\r\n")
    assert one.read_bytes() == b"also mine"


def test_a_capture_answer_names_the_pdf_page_where_its_sentence_starts(
    studied: dict[str, Any],
) -> None:
    """#888: the toast's page, as the files name it; a text document has none."""
    client, doc = studied["client"], studied["doc"]
    data = page_data(client, doc)
    on_one, on_two = (
        [n for n in sentences(data) if data["chunks"][n][2] == chapter][-1] for chapter in (0, 1)
    )
    assert capture(client, doc, "note", on_two, data["audiobook"], "Why?")["page"] == 2
    assert capture(client, doc, "quote", on_one, data["audiobook"])["page"] == 1
    text = make(client, b"Sleep came late. We measured it twice.\n", "note.txt")["doc"]["id"]
    text_data = page_data(client, text)
    answer = capture(client, text, "mark", sentences(text_data)[0], text_data["audiobook"])
    assert answer["page"] is None


def test_an_epub_with_page_markers_names_the_printed_page_in_the_answer_and_the_file(
    studied: dict[str, Any],
) -> None:
    """#135: the printed page as the file's page markers state it, in the toast's answer
    and in a saved file alike."""
    client, folder = studied["client"], studied["folder"]
    book = make(client, make_epub(FRONT, CHAPTER, EPUB_BACK), "markers.epub")["doc"]["id"]
    data = page_data(client, book)
    first, last = sentences(data)[0], sentences(data)[-1]
    assert capture(client, book, "mark", first, data["audiobook"])["page"] == "xi"
    assert capture(client, book, "quote", last, data["audiobook"])["page"] == "4"
    export(client, folder, "csv")
    rows = rows_of(folder / "Captures.csv")
    assert [row[:3] for row in rows if not row[0].endswith(".pdf")][1:] == [
        ["markers.epub", "mark", "xi"],
        ["markers.epub", "quote", "4"],
    ]


def test_a_yes_for_another_file_asks_again_only_when_the_new_file_is_there(
    studied: dict[str, Any],
) -> None:
    """#975: the yes was for Captures.ris, the language changed since, so the request now
    writes Fundstücke.ris. With no such file it is written, never over anything; with one
    there the question names it, a file that exists."""
    client, folder = studied["client"], studied["folder"]
    (folder / "Captures.ris").write_bytes(b"mine")
    client.cookies.set("sci2audio-language", "de")
    saved = export(client, folder, "ris", overwrite=True, file="Captures.ris")
    assert saved["file"] == "Fundstücke.ris"
    assert (folder / "Fundstücke.ris").read_bytes().startswith(b"TY  - GEN\r\n")
    assert (folder / "Captures.ris").read_bytes() == b"mine"
    (folder / "Fundstücke.ris").write_bytes(b"also mine")
    again = export(client, folder, "ris", 409, overwrite=True, file="Captures.ris")
    assert (again["error"], again["file"]) == ("export-exists", "Fundstücke.ris")
    assert (folder / again["file"]).is_file()
    assert (folder / "Fundstücke.ris").read_bytes() == b"also mine"
    assert sorted(p.name for p in folder.iterdir()) == ["Captures.ris", "Fundstücke.ris"]


def test_a_new_file_that_appears_during_a_yes_for_another_is_never_replaced(
    studied: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """#975: the yes was for another file, so the new one is written without `overwrite`,
    and one put there meanwhile is asked about, not replaced."""
    client, folder = studied["client"], studied["folder"]
    (folder / "Captures.ris").write_bytes(b"mine")
    real = capture_export.write_bytes_atomically

    def appears(target: Path, data: bytes, *, overwrite: bool) -> None:
        target.write_bytes(b"theirs")
        real(target, data, overwrite=overwrite)

    monkeypatch.setattr(capture_export, "write_bytes_atomically", appears)
    client.cookies.set("sci2audio-language", "de")
    asked = export(client, folder, "ris", 409, overwrite=True, file="Captures.ris")
    assert (asked["error"], asked["file"]) == ("export-exists", "Fundstücke.ris")
    assert (folder / "Fundstücke.ris").read_bytes() == b"theirs"


def refused_replace(
    monkeypatch: pytest.MonkeyPatch, *, windows: bool, code: int, winerror: int | None
) -> None:
    """Replacing refused after the folder took the new file's partial, as `windows` (or
    macOS and Linux) refuses it: `winerror` 32 is a sharing violation, 5 access denied, as
    Windows says while another program holds the file open (after the retries); a sticky
    folder or an immutable file gives EACCES or EPERM elsewhere (#990, #1003)."""
    from sci2audio.app import files
    from sci2audio.web import api

    def refused(partial: Path | str, target: Path | str) -> None:
        error = PermissionError(code, os.strerror(code), str(partial), None, str(target))
        error.winerror = winerror  # type: ignore[attr-defined]  # only Windows sets it
        raise error

    monkeypatch.setattr(files, "_replace_once", refused)
    monkeypatch.setattr(api, "_IS_WINDOWS", windows)


@pytest.mark.parametrize("winerror", [32, 33, 5])
def test_replacing_a_file_another_program_holds_open_names_the_file(
    studied: dict[str, Any], monkeypatch: pytest.MonkeyPatch, winerror: int
) -> None:
    """#990: on Windows the file is held, not the folder refused; the old file stays."""
    client, folder = studied["client"], studied["folder"]
    target = folder / "Captures.csv"
    target.write_bytes(b"open in Excel")
    refused_replace(monkeypatch, windows=True, code=errno.EACCES, winerror=winerror)
    answer = export(client, folder, "csv", 423, overwrite=True, file="Captures.csv")
    assert answer["error"] == "export-file-held"
    assert (answer["file"], answer["folder"]) == ("Captures.csv", str(folder))
    assert "Captures.csv" in answer["message"]
    assert target.read_bytes() == b"open in Excel"
    assert sorted(p.name for p in folder.iterdir()) == ["Captures.csv"]  # no partial file


REFUSED_NOT_HELD = [
    pytest.param(False, errno.EACCES, None, id="posix-sticky-folder"),
    pytest.param(False, errno.EPERM, None, id="posix-immutable-file"),
    pytest.param(False, errno.EACCES, 32, id="posix-never-held"),
    pytest.param(True, errno.EACCES, None, id="windows-no-code"),
    pytest.param(True, errno.EACCES, 1920, id="windows-other-code"),
]


@pytest.mark.parametrize(("windows", "code", "winerror"), REFUSED_NOT_HELD)
def test_a_refused_replace_that_is_no_held_file_never_blames_another_program(
    studied: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    windows: bool,
    code: int,
    winerror: int | None,
) -> None:
    """#1003: on macOS and Linux an open file never blocks a replace, so a refusal there
    (a sticky folder, an immutable flag) names the file as refused, not held, and so does
    a Windows refusal that is no sharing violation. The old file stays, no partial."""
    client, folder = studied["client"], studied["folder"]
    target = folder / "Captures.csv"
    target.write_bytes(b"old")
    refused_replace(monkeypatch, windows=windows, code=code, winerror=winerror)
    answer = export(client, folder, "csv", 403, overwrite=True, file="Captures.csv")
    assert answer["error"] == "export-file-refused"
    assert (answer["file"], answer["folder"]) == ("Captures.csv", str(folder))
    assert "Captures.csv" in answer["message"]
    assert "program" not in answer["message"]
    assert target.read_bytes() == b"old"
    assert sorted(p.name for p in folder.iterdir()) == ["Captures.csv"]


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="not as root")
def test_access_denied_on_windows_for_a_read_only_file_is_no_held_file(
    studied: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1003: Windows says access denied (5) for a read-only file too, which no program
    holds: that refusal names the file as refused."""
    client, folder = studied["client"], studied["folder"]
    target = folder / "Captures.csv"
    target.write_bytes(b"old")
    target.chmod(0o444)
    refused_replace(monkeypatch, windows=True, code=errno.EACCES, winerror=5)
    try:
        answer = export(client, folder, "csv", 403, overwrite=True, file="Captures.csv")
    finally:
        target.chmod(0o644)
    assert answer["error"] == "export-file-refused"
    assert target.read_bytes() == b"old"
    assert sorted(p.name for p in folder.iterdir()) == ["Captures.csv"]


@pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0, reason="POSIX permissions, not as root"
)
def test_replacing_in_a_folder_it_may_not_write_into_names_the_folder(
    studied: dict[str, Any],
) -> None:
    """#990: a folder that refuses the new file is still the folder's fault."""
    client, folder = studied["client"], studied["folder"]
    target = folder / "Captures.csv"
    target.write_bytes(b"old")
    folder.chmod(0o500)
    try:
        refused = export(client, folder, "csv", 403, overwrite=True, file="Captures.csv")
    finally:
        folder.chmod(0o700)
    assert refused["error"] == "export-folder-refused"
    assert target.read_bytes() == b"old"
    assert sorted(p.name for p in folder.iterdir()) == ["Captures.csv"]


def test_a_folder_with_the_files_name_is_named_and_never_offered_to_replace(
    studied: dict[str, Any],
) -> None:
    client, folder = studied["client"], studied["folder"]
    (folder / "Captures.md").mkdir()
    (folder / "Captures.md" / "inside.txt").write_text("kept", encoding="utf-8")
    for yes in ({}, {"overwrite": True, "file": "Captures.md"}):
        answer = export(client, folder, "md", 422, **yes)
        assert answer["error"] == "export-name-is-folder"
    assert (folder / "Captures.md" / "inside.txt").read_text(encoding="utf-8") == "kept"
    assert sorted(p.name for p in folder.iterdir()) == ["Captures.md"]


def test_a_path_too_long_is_named(studied: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    def too_long(target: Path, data: bytes, *, overwrite: bool) -> None:
        raise OSError(errno.ENAMETOOLONG, "File name too long", str(target))

    monkeypatch.setattr(capture_export, "write_bytes_atomically", too_long)
    folder = studied["folder"]
    assert export(studied["client"], folder, "md", 422)["error"] == "export-name-too-long"
    assert list(folder.iterdir()) == []


def test_a_sentence_split_over_a_page_break_has_the_page_where_it_starts(
    tmp_path: Path,
) -> None:
    """The layout reads the sentence as two blocks, the second, on page 2, holding most of
    it: the finder places it there, but the export names page 1, where it starts."""
    voice = FakeVoice()
    config = make_config(tmp_path)
    app = create_app(config, voice=lambda models_dir: voice.source(), clock=FakeClock())
    client = program(app, config)
    pdf = make_pdf(
        [
            Text("Introduction", 72, 80, size=14),
            Text("Sleep came first. The effect held after", 72, 100, size=11),
        ],
        [
            Text("controlling for age, caffeine, the season and the time of day in", 72, 100),
            Text("every one of the groups of shift workers we followed for a year.", 72, 114),
        ],
    )
    doc = make(client, pdf, "split.pdf")["doc"]["id"]
    work = work_of(config, doc)
    document = load_document(work)
    texts = [block.text for block in document.blocks]
    first = next(n for n, text in enumerate(texts) if text.endswith("held after"))
    second = next(n for n, text in enumerate(texts) if text.startswith("controlling"))
    assert first < second  # two blocks: the finder goes across them
    sentence = f"The effect held after {texts[second]}"
    assert len(texts[second]) > len("The effect held after")
    data = page_data(client, doc)
    capture(client, doc, "quote", sentences(data)[1], data["audiobook"])
    stored = file_of(work)
    stored["captures"][0]["anchor"] = {
        "block": second,
        "start": 0,
        "end": len(texts[second]),
        "text": sentence,
    }
    (work / CAPTURES).write_text(json.dumps(stored), encoding="utf-8")
    assert finder(document)(Anchor(second, 0, len(texts[second]), sentence)) == (
        first,
        texts[first].index("The effect"),
    )
    folder = tmp_path / "exports"
    folder.mkdir()
    export(client, folder, "csv")
    (row,) = rows_of(folder / "Captures.csv")[1:]
    assert (row[2], row[3]) == ("1", sentence)


@pytest.mark.parametrize(
    ("folder", "status", "kind"),
    [
        ("", 422, "export-folder-needed"),
        ("exports", 422, "export-folder-needed"),
        ("~/exports", 422, "export-folder-needed"),
    ],
)
def test_a_folder_that_is_not_a_full_path_is_refused(
    studied: dict[str, Any], folder: str, status: int, kind: str
) -> None:
    assert export(studied["client"], folder, "md", status)["error"] == kind


def test_a_missing_folder_or_a_file_in_its_place_is_named(studied: dict[str, Any]) -> None:
    client, folder = studied["client"], studied["folder"]
    gone = export(client, folder / "not-there", "md", 422)
    assert gone["error"] == "export-folder-missing"
    assert not (folder / "not-there").exists()  # never made
    a_file = folder / "a-file"
    a_file.write_text("x", encoding="utf-8")
    assert export(client, a_file, "md", 422)["error"] == "export-folder-missing"
    nul = client.post(URL, json={"format": "md", "folder": f"{folder}\x00x"})
    assert nul.status_code == 422
    body = json.dumps({"format": "md", "folder": f"{folder}/\ud800"})  # escaped as \ud800
    surrogate = client.post(URL, content=body, headers={"content-type": "application/json"})
    assert (surrogate.status_code, surrogate.json()["error"]) == (422, "invalid")
    assert sorted(p.name for p in folder.iterdir()) == ["a-file"]


@pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0, reason="POSIX permissions, not as root"
)
def test_a_folder_it_may_not_write_into_is_named(studied: dict[str, Any]) -> None:
    folder = studied["folder"]
    folder.chmod(0o500)
    try:
        refused = export(studied["client"], folder, "csv", 403)
    finally:
        folder.chmod(0o700)
    assert refused["error"] == "export-folder-refused"
    assert list(folder.iterdir()) == []


def test_a_full_disk_leaves_no_file_and_says_so(
    studied: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from sci2audio.app import files

    def full(partial: Path, content: str | bytes) -> None:
        assert isinstance(content, bytes)
        partial.write_bytes(content[: len(content) // 2])
        raise OSError(errno.ENOSPC, "No space left on device", str(partial))

    monkeypatch.setattr(files, "_write_partial", full)
    folder = studied["folder"]
    answer = export(studied["client"], folder, "md", 507)
    assert answer["error"] == "disk-full"
    assert list(folder.iterdir()) == []
    # replacing on a yes: the old file stays as it was
    (folder / "Captures.csv").write_bytes(b"old")
    export(studied["client"], folder, "csv", 507, overwrite=True, file="Captures.csv")
    assert (folder / "Captures.csv").read_bytes() == b"old"
    assert sorted(p.name for p in folder.iterdir()) == ["Captures.csv"]


def test_the_folder_removed_during_the_write_is_named(
    studied: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = studied["folder"]
    real = capture_export.write_bytes_atomically

    def vanish(target: Path, data: bytes, *, overwrite: bool) -> None:
        folder.rmdir()
        real(target, data, overwrite=overwrite)

    monkeypatch.setattr(capture_export, "write_bytes_atomically", vanish)
    assert export(studied["client"], folder, "csv", 422)["error"] == "export-folder-missing"
    assert not folder.exists()


def test_another_failure_says_nothing_was_half_written(
    studied: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(target: Path, data: bytes, *, overwrite: bool) -> None:
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(capture_export, "write_bytes_atomically", broken)
    folder = studied["folder"]
    assert export(studied["client"], folder, "ris", 500)["error"] == "export-failed"
    assert list(folder.iterdir()) == []


def test_the_route_needs_the_token_and_the_origin(studied: dict[str, Any]) -> None:
    app, config, folder = studied["app"], studied["config"], studied["folder"]
    body = {"format": "md", "folder": str(folder)}
    assert anonymous(app).post(URL, json=body).status_code == 401
    foreign = browser(app, config).post(URL, json=body, headers={"Origin": "http://evil.test"})
    assert foreign.status_code == 403
    no_origin = browser(app, config).post(URL, json=body)
    assert no_origin.status_code == 403  # a cookie alone is not enough to write
    same = browser(app, config).post(URL, json=body, headers={"Origin": ORIGIN})
    assert same.status_code == 201
    assert sorted(p.name for p in folder.iterdir()) == ["Captures.md"]


def test_without_captures_nothing_is_saved(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    client = program(create_app(config), config)
    (tmp_path / "exports").mkdir()
    answer = export(client, tmp_path / "exports", "csv", 422)
    assert answer["error"] == "export-empty"
    assert list((tmp_path / "exports").iterdir()) == []


def test_an_unreadable_captures_file_is_left_out_and_left_as_it_is(
    studied: dict[str, Any],
) -> None:
    path = studied["work"] / CAPTURES
    path.write_text("{not json", encoding="utf-8")
    saved = export(studied["client"], studied["folder"], "csv")
    assert saved["count"] == 1  # the other document's quote
    assert path.read_text(encoding="utf-8") == "{not json"


# ---- the page ---------------------------------------------------------------------------


def test_the_page_offers_the_three_files_each_with_its_folder(studied: dict[str, Any]) -> None:
    client, config = studied["client"], studied["config"]
    root = page(client)
    aside = root.by_id("capture-export")
    assert aside is not None
    assert aside.one(tag="h2").text == "Save as files"
    count = aside.by_id("export-count")
    assert count is not None
    assert count.text == "Saves the 4 captures shown."
    targets = aside.all("target")
    # no Zotero (RIS) file while that export is on hold (#1050); the API still writes one
    # and the cards' file for Anki (#1692)
    assert [t.attrs.get("data-format") for t in targets] == ["md", "csv", "anki"]
    assert [t.one(tag="h3").text for t in targets] == ["Obsidian", "Table", "Anki"]
    for target in targets:
        form = target.attrs["data-format"]
        field = target.by_id(f"export-folder-{form}")
        assert field is not None
        assert field.attrs.get("value") == str(config.output_folder)  # the audiobook folder
        button = target.by_id(f"export-save-{form}")
        assert button is not None
        assert "disabled" in button.attrs  # until the script is in (#350)
        state = target.by_id(f"export-state-{form}")
        assert state is not None
        assert state.text == "Not saved yet"
        assert state.all(tag="svg")  # an icon beside the word
    filtered = page(client, type="quote")
    count = filtered.by_id("export-count")
    assert count is not None
    assert count.text == "Saves the 2 captures shown."


def test_the_page_offers_no_export_without_captures(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    client = program(create_app(config), config)
    assert page(client).by_id("capture-export") is None


def test_the_export_in_german(studied: dict[str, Any]) -> None:
    client = studied["client"]
    client.cookies.set("sci2audio-language", "de")
    root = page(client)
    aside = root.by_id("capture-export")
    assert aside is not None
    assert aside.one(tag="h2").text == "Als Dateien speichern"
    assert [t.one(tag="h3").text for t in aside.all("target")] == ["Obsidian", "Tabelle", "Anki"]
    state = aside.by_id("export-state-csv")
    assert state is not None
    assert state.text == "Noch nicht gespeichert"


# ---- Save as… (#1049) -----------------------------------------------------------------------
# In the app window the server asks the system's save dialog through the window it owns; the
# page never gets a path-picking power of its own. Tests replace the dialog with a stand-in.

SAVE_AS = "/api/v1/captures/save-as"
FILE = "/api/v1/captures/file"


class StandIn:
    """The window's save dialog: answers `answer` (a path, or None for Cancel) or raises it."""

    def __init__(self, answer: Path | Exception | None) -> None:
        self.answer = answer
        self.asked: list[str] = []

    def ask(self, name: str) -> Path | None:
        self.asked.append(name)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def with_dialog(studied: dict[str, Any], answer: Path | Exception | None) -> StandIn:
    dialog = StandIn(answer)
    studied["app"].state.sci2audio.save_dialog = dialog
    return dialog


def save_as(client: Any, form: str, status: int = 201, **more: Any) -> Any:
    answer = client.post(SAVE_AS, json={"format": form, **more})
    assert answer.status_code == status, answer.text
    return None if status == 204 else answer.json()


@pytest.fixture
def elsewhere(tmp_path: Path) -> Path:
    folder = tmp_path / "chosen"
    folder.mkdir()
    return folder


@pytest.mark.parametrize("form", ["md", "csv", "ris"])
def test_save_as_writes_the_exact_export_bytes_where_the_dialog_chose(
    studied: dict[str, Any], elsewhere: Path, form: str
) -> None:
    client, folder = studied["client"], studied["folder"]
    export(client, folder, form)
    chosen = elsewhere / f"My own name.{form}"
    dialog = with_dialog(studied, chosen)
    saved = save_as(client, form)
    assert dialog.asked == [f"Captures.{form}"]  # the name the folder export gives
    assert saved == {"file": chosen.name, "folder": str(elsewhere), "path": str(chosen), "count": 4}
    assert chosen.read_bytes() == (folder / f"Captures.{form}").read_bytes()
    assert sorted(p.name for p in elsewhere.iterdir()) == [chosen.name]  # no partial file


def test_save_as_suggests_the_title_for_one_document_and_the_german_name(
    studied: dict[str, Any], elsewhere: Path
) -> None:
    client = studied["client"]
    dialog = with_dialog(studied, elsewhere / "x.md")
    save_as(client, "md", document=studied["doc"], type="note")
    client.cookies.set("sci2audio-language", "de")
    save_as(client, "csv")
    assert dialog.asked[1] == "Fundstücke.csv"
    assert dialog.asked[0].endswith(".md")
    assert dialog.asked[0] != "Captures.md"


def test_cancel_writes_nothing_and_is_no_error(studied: dict[str, Any], elsewhere: Path) -> None:
    dialog = with_dialog(studied, None)
    answer = studied["client"].post(SAVE_AS, json={"format": "md"})
    assert (answer.status_code, answer.content) == (204, b"")
    assert dialog.asked == ["Captures.md"]
    assert list(elsewhere.iterdir()) == []
    assert list(studied["folder"].iterdir()) == []


def test_the_dialogs_replace_question_is_the_yes_to_replace(
    studied: dict[str, Any], elsewhere: Path
) -> None:
    """The system's dialog asked before it answered a file that is there; no second
    question, no 409."""
    chosen = elsewhere / "Captures.md"
    chosen.write_bytes(b"mine")
    with_dialog(studied, chosen)
    save_as(studied["client"], "md")
    assert chosen.read_bytes().startswith(b"# ")
    assert sorted(p.name for p in elsewhere.iterdir()) == ["Captures.md"]


@pytest.mark.parametrize(
    ("windows", "winerror", "status", "kind"),
    [(True, 32, 423, "export-file-held"), (False, None, 403, "export-file-refused")],
    ids=["held-open", "refused"],
)
def test_a_held_or_refused_file_gives_the_folder_exports_errors(
    studied: dict[str, Any],
    elsewhere: Path,
    monkeypatch: pytest.MonkeyPatch,
    windows: bool,
    winerror: int | None,
    status: int,
    kind: str,
) -> None:
    chosen = elsewhere / "Captures.csv"
    chosen.write_bytes(b"open in Excel")
    with_dialog(studied, chosen)
    refused_replace(monkeypatch, windows=windows, code=errno.EACCES, winerror=winerror)
    answer = save_as(studied["client"], "csv", status)
    assert answer["error"] == kind
    assert (answer["file"], answer["folder"]) == ("Captures.csv", str(elsewhere))
    assert chosen.read_bytes() == b"open in Excel"
    assert sorted(p.name for p in elsewhere.iterdir()) == ["Captures.csv"]


@pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0, reason="POSIX permissions, not as root"
)
def test_a_folder_that_refuses_the_file_is_named(studied: dict[str, Any], elsewhere: Path) -> None:
    with_dialog(studied, elsewhere / "Captures.md")
    elsewhere.chmod(0o500)
    try:
        refused = save_as(studied["client"], "md", 403)
    finally:
        elsewhere.chmod(0o700)
    assert refused["error"] == "export-folder-refused"
    assert list(elsewhere.iterdir()) == []


def test_a_full_disk_leaves_no_partial_file_and_the_old_one_as_it_was(
    studied: dict[str, Any], elsewhere: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sci2audio.app import files

    def full(partial: Path, content: str | bytes) -> None:
        assert isinstance(content, bytes)
        partial.write_bytes(content[: len(content) // 2])
        raise OSError(errno.ENOSPC, "No space left on device", str(partial))

    monkeypatch.setattr(files, "_write_partial", full)
    with_dialog(studied, elsewhere / "Captures.md")
    assert save_as(studied["client"], "md", 507)["error"] == "disk-full"
    assert list(elsewhere.iterdir()) == []
    (elsewhere / "Captures.md").write_bytes(b"old")
    save_as(studied["client"], "md", 507)
    assert (elsewhere / "Captures.md").read_bytes() == b"old"
    assert sorted(p.name for p in elsewhere.iterdir()) == ["Captures.md"]


def test_the_folder_removed_during_the_write_leaves_nothing(
    studied: dict[str, Any], elsewhere: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = capture_export.write_bytes_atomically

    def vanish(target: Path, data: bytes, *, overwrite: bool) -> None:
        elsewhere.rmdir()
        real(target, data, overwrite=overwrite)

    monkeypatch.setattr(capture_export, "write_bytes_atomically", vanish)
    with_dialog(studied, elsewhere / "Captures.md")
    answer = save_as(studied["client"], "md", 422)
    assert answer["error"] == "export-folder-missing"
    assert not elsewhere.exists()


def test_a_folder_chosen_as_the_file_is_never_replaced(
    studied: dict[str, Any], elsewhere: Path
) -> None:
    (elsewhere / "Captures.md").mkdir()
    with_dialog(studied, elsewhere / "Captures.md")
    assert save_as(studied["client"], "md", 422)["error"] == "export-name-is-folder"
    assert (elsewhere / "Captures.md").is_dir()


def test_without_a_window_or_with_a_dialog_that_fails_nothing_is_written(
    studied: dict[str, Any], elsewhere: Path
) -> None:
    client = studied["client"]
    assert save_as(client, "md", 409)["error"] == "save-dialog-unavailable"  # a plain browser
    with_dialog(studied, RuntimeError("the engine is gone"))
    assert save_as(client, "md", 503)["error"] == "save-dialog-unavailable"
    with_dialog(studied, Path("relative.md"))  # never a path the dialog would give
    assert save_as(client, "md", 503)["error"] == "save-dialog-unavailable"
    assert list(elsewhere.iterdir()) == []
    assert not Path("relative.md").exists()


class SwallowingEngine:
    """A window whose save dialog, as pywebview's winforms engine does on Windows, logs its
    own error to pywebview's logger and answers None, as a Cancel does (#1434)."""

    class FileDialog:
        SAVE = 30

    def create_file_dialog(self, dialog_type: Any, **options: Any) -> Any:
        try:
            raise OSError("ShowDialog failed")
        except OSError as e:
            logging.getLogger("pywebview").exception(f"Error invoking {dialog_type} dialog: {e}")
            return None


def test_a_window_dialog_that_failed_to_open_says_nothing_was_saved(
    studied: dict[str, Any], elsewhere: Path
) -> None:
    """Through the window's own dialog (#1434): the page gets the "could not save" error,
    not the silence of a Cancel."""
    engine = SwallowingEngine()
    studied["app"].state.sci2audio.save_dialog = window.NativeSaveDialog(engine, engine)
    answer = save_as(studied["client"], "md", 503)
    assert answer["error"] == "save-dialog-unavailable"
    assert list(elsewhere.iterdir()) == []


def test_one_save_dialog_at_a_time(studied: dict[str, Any], elsewhere: Path) -> None:
    import threading

    gate, inside = threading.Event(), threading.Event()

    class Slow(StandIn):
        def ask(self, name: str) -> Path | None:
            inside.set()
            gate.wait(10)
            return super().ask(name)

    dialog = Slow(None)
    studied["app"].state.sci2audio.save_dialog = dialog
    client = studied["client"]
    first = threading.Thread(target=save_as, args=(client, "md", 204))
    first.start()
    try:
        assert inside.wait(10)
        assert save_as(client, "csv", 409)["error"] == "save-dialog-open"
    finally:
        gate.set()
        first.join(10)
    assert dialog.asked == ["Captures.md"]
    save_as(client, "csv", 204)  # once it closed, the next one opens


def test_save_as_refuses_nothing_shown_and_needs_the_token_and_the_origin(
    studied: dict[str, Any], elsewhere: Path
) -> None:
    app, config, client = studied["app"], studied["config"], studied["client"]
    dialog = with_dialog(studied, elsewhere / "x.md")
    assert save_as(client, "md", 404, document="f" * 16)["error"] == "not-found"
    assert anonymous(app).post(SAVE_AS, json={"format": "md"}).status_code == 401
    assert browser(app, config).post(SAVE_AS, json={"format": "md"}).status_code == 403
    assert dialog.asked == []  # no dialog for a request refused
    assert list(elsewhere.iterdir()) == []


def test_without_captures_no_dialog_opens(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    app = create_app(config)
    dialog = StandIn(tmp_path / "x.md")
    app.state.sci2audio.save_dialog = dialog
    answer = program(app, config).post(SAVE_AS, json={"format": "md"})
    assert (answer.status_code, answer.json()["error"]) == (422, "export-empty")
    assert dialog.asked == []


# ---- Save as… in a plain browser: a download (#1049) ------------------------------------------


@pytest.mark.parametrize("form", ["md", "csv", "ris"])
def test_the_download_is_the_folder_exports_bytes_under_its_name(
    studied: dict[str, Any], form: str
) -> None:
    client, folder = studied["client"], studied["folder"]
    export(client, folder, form, type="quote")
    got = client.get(FILE, params={"format": form, "type": "quote"})
    assert got.status_code == 200, got.text
    assert got.content == (folder / f"Captures.{form}").read_bytes()
    assert got.headers["content-disposition"] == (
        f"attachment; filename=\"Captures.{form}\"; filename*=UTF-8''Captures.{form}"
    )
    assert got.headers["cache-control"] == "no-store"
    assert list(folder.iterdir()) == [folder / f"Captures.{form}"]  # nothing else written


def test_the_download_names_a_german_file_and_a_title(studied: dict[str, Any]) -> None:
    client = studied["client"]
    client.cookies.set("sci2audio-language", "de")
    got = client.get(FILE, params={"format": "csv"})
    assert got.headers["content-disposition"] == (
        "attachment; filename=\"Fundst_cke.csv\"; filename*=UTF-8''Fundst%C3%BCcke.csv"
    )
    assert got.content.startswith(b"\xef\xbb\xbf")
    one = client.get(FILE, params={"format": "md", "document": studied["doc"]})
    assert one.status_code == 200
    assert "Captures" not in one.headers["content-disposition"]


def test_the_download_refuses_nothing_shown_and_needs_the_token(
    studied: dict[str, Any], tmp_path: Path
) -> None:
    client, app = studied["client"], studied["app"]
    assert client.get(FILE, params={"format": "md", "document": "f" * 16}).status_code == 404
    assert client.get(FILE, params={"format": "pdf"}).status_code == 422
    assert anonymous(app).get(FILE, params={"format": "md"}).status_code == 401
    cookie = browser(app, studied["config"]).get(FILE, params={"format": "md"})
    assert cookie.status_code == 200  # the page's own download, by its cookie
    config = make_config(tmp_path / "empty")
    empty = program(create_app(config), config).get(FILE, params={"format": "md"})
    assert (empty.status_code, empty.json()["error"]) == (422, "export-empty")


def test_the_page_says_how_save_as_saves(studied: dict[str, Any], elsewhere: Path) -> None:
    client = studied["client"]
    for mode, dialog in (("download", None), ("dialog", StandIn(None))):
        studied["app"].state.sci2audio.save_dialog = dialog
        aside = page(client).by_id("capture-export")
        assert aside is not None
        assert aside.attrs["data-save-as"] == mode
        hint = aside.by_id("export-save-as-hint")
        assert hint is not None
        assert hint.text == strings("en")(f"export.save_as_{mode}")
        for form in ("md", "csv"):
            button = aside.by_id(f"export-save-as-{form}")
            assert button is not None
            assert button.text == "Save as…"
            assert "disabled" in button.attrs  # until the script is in (#350)
    client.cookies.set("sci2audio-language", "de")
    button = page(client).by_id("export-save-as-md")
    assert button is not None
    assert button.text == "Speichern unter …"


# ---- cards (#1692) ---------------------------------------------------------------------------

BACK = 'How often?\n"Twice",\tthe text says.'


def with_card(work: Path) -> str:
    """A card on the quote's sentence (page 2), written into the file as the C key will."""
    data = file_of(work)
    quote = next(c for c in data["captures"] if c["type"] == "quote")
    data["captures"].append({**quote, "id": "00000000000000cd", "type": "card", "text": BACK})
    data["version"] = 2
    text = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
    (work / CAPTURES).write_text(text, encoding="utf-8")
    return str(quote["anchor"]["text"])


def test_the_anki_file_holds_the_cards_alone_and_is_never_replaced_without_a_yes(
    studied: dict[str, Any],
) -> None:
    client, folder, work, doc = (studied[k] for k in ("client", "folder", "work", "doc"))
    front = with_card(work)
    before = (work / CAPTURES).read_bytes()
    saved = export(client, folder, "anki")
    assert saved == {
        "file": "Captures-anki.txt",
        "folder": str(folder),
        "path": str(folder / "Captures-anki.txt"),
        "count": 1,
    }
    expected = (
        "#separator:tab\n#html:false\n#tags column:3\n"
        f'{front}\t"How often? ""Twice"", the text says."\tsci2audio sleep.pdf\n'
    ).encode()
    assert (folder / "Captures-anki.txt").read_bytes() == expected
    # one document names the file; the type filter "card" shows the same cards
    one = export(client, folder, "anki", document=doc, type="card")
    assert (one["file"], one["count"]) == ("sleep.pdf-anki.txt", 1)
    assert (folder / "sleep.pdf-anki.txt").read_bytes() == expected
    # a file there is asked about, and replaced only for the yes to that file
    (folder / "Captures-anki.txt").write_bytes(b"mine")
    there = export(client, folder, "anki", 409)
    assert (there["error"], there["file"]) == ("export-exists", "Captures-anki.txt")
    assert (folder / "Captures-anki.txt").read_bytes() == b"mine"
    other_yes = export(client, folder, "anki", 409, overwrite=True, file="Captures.csv")
    assert other_yes["error"] == "export-exists"
    assert (folder / "Captures-anki.txt").read_bytes() == b"mine"
    export(client, folder, "anki", overwrite=True, file="Captures-anki.txt")
    assert (folder / "Captures-anki.txt").read_bytes() == expected
    assert sorted(p.name for p in folder.iterdir()) == ["Captures-anki.txt", "sleep.pdf-anki.txt"]
    assert (work / CAPTURES).read_bytes() == before  # saving reads only


def test_an_anki_file_of_no_card_is_not_saved(studied: dict[str, Any]) -> None:
    client, folder, work, other = (studied[k] for k in ("client", "folder", "work", "other"))
    assert export(client, folder, "anki", 422)["error"] == "export-empty"  # no card yet
    with_card(work)
    assert export(client, folder, "anki", 422, type="note")["error"] == "export-empty"
    assert export(client, folder, "anki", 422, document=other)["error"] == "export-empty"
    assert list(folder.iterdir()) == []


def test_cards_in_the_markdown_and_csv_files_and_none_in_the_ris_file(
    studied: dict[str, Any],
) -> None:
    client, folder, work, ids = (studied[k] for k in ("client", "folder", "work", "ids"))
    doc = studied["doc"]
    front = with_card(work)
    first = sentence_of(work, ids["mark"])
    assert export(client, folder, "md", document=doc)["count"] == 4
    assert (folder / "sleep.pdf.md").read_text(encoding="utf-8") == (
        f"# sleep.pdf\n\n## Note · p. 1\n\n> {first}\n\n=1+1, ask Sam.\n\n"
        f"## Mark · p. 1\n\n> {first}\n\n## Quote · p. 2\n\n> {front}\n\n"
        f'## Cards\n\n### Card · p. 2\n\n> {front}\n\nHow often?\n"Twice",\tthe text says.\n'
    )
    assert export(client, folder, "csv", document=doc)["count"] == 4
    header, *rows = rows_of(folder / "sleep.pdf.csv")
    assert header == ["document", "type", "page", "sentence", "text"]
    # on one sentence the dock's order: the quote, then the card
    assert [row[1] for row in rows] == ["note", "mark", "quote", "card"]
    assert rows[3] == ["sleep.pdf", "card", "2", front, BACK]
    ris = export(client, folder, "ris", document=doc)
    assert ris["count"] == 3
    text = (folder / "sleep.pdf.ris").read_text(encoding="utf-8")
    assert "Card" not in text
    assert "How often?" not in text
    assert export(client, folder, "ris", 422, type="card")["error"] == "export-empty"
    german = client.post(
        URL,
        json={"format": "md", "folder": str(folder), "type": "card"},
        headers={"accept-language": "de"},
    )
    assert german.status_code == 201, german.text
    assert (folder / "Fundstücke.md").read_text(encoding="utf-8") == (
        f"# sleep.pdf\n\n## Lernkarten\n\n### Karte · S. 2\n\n> {front}\n\n"
        'How often?\n"Twice",\tthe text says.\n'
    )


def test_the_anki_file_downloads_under_its_name_and_the_page_offers_it(
    studied: dict[str, Any],
) -> None:
    client, work = studied["client"], studied["work"]
    html = client.get("/captures").text
    assert 'id="export-anki" data-format="anki" data-only="card"' in html
    assert 'data-cards="0"' in html
    assert "Save Anki file" in html
    with_card(work)
    assert 'data-cards="1"' in client.get("/captures").text
    assert 'data-cards="0"' in client.get("/captures", params={"type": "note"}).text
    assert 'data-cards="1"' in client.get("/captures", params={"type": "card"}).text
    assert "Anki-Datei speichern" in client.get("/captures", headers={"accept-language": "de"}).text
    got = client.get("/api/v1/captures/file", params={"format": "anki"})
    assert got.status_code == 200, got.text
    assert got.headers["content-type"] == "text/plain; charset=utf-8"
    assert 'filename="Captures-anki.txt"' in got.headers["content-disposition"]
    assert got.content.startswith(b"#separator:tab\n#html:false\n#tags column:3\n")
    assert got.content.count(b"\n") == 4
