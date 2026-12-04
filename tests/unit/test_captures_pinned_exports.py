"""The captures files byte for byte, pinned before #1540 shares the capturing-off reading
and the placing in the document with the exports (#1541): Markdown, RIS and CSV of every
document and of one, a type filter, the German headings and file name, and the same bytes
from the download and in the text Copy takes.

Three documents, in the Library's order (the store lists the newest source file first; the
tests date them so): other.pdf, whose captures file can't be read, so it is left out and
left as it is; rest.md, a Markdown file that states its title, author, date and DOI and
has no pages; and sleep.pdf with captures on both its pages, two on one sentence its
audiobook reads in two pieces and one whose sentence is not found. In a document, captures
follow where their sentence is found in it, the dock's order (note, quote, mark) on one
sentence, and those not found last; the audiobook plays no part.

Only an audio job is run of each, so none has the `about.json` the script job (Prepare)
writes, and each is titled by its file's name. `test_a_prepared_document_is_titled_as_it_states`
pins the other branch: rest.md prepared, titled "Rest and Work" with its author.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_captures_pinned import LONG, LOST, Node, Shelf, entry, group_shows, keyless
from web_helpers import offline, pdf_bytes, upload, wait  # noqa: F401

pytestmark = pytest.mark.usefixtures("offline")

REST_MD = """---
title: Rest and Work
author: Ada Lovelace
date: 2019-05-01
doi: 10.1234/abcd.5678
---

# Results

Rest came never. Work came early.
"""

RESULTS = {"block": 0, "start": 0, "end": 7, "text": "Results"}
NEVER = {"block": 1, "start": 0, "end": 16, "text": "Rest came never."}
EARLY = {"block": 1, "start": 17, "end": 33, "text": "Work came early."}

REST_CAPTURES = (
    ("00000000000000b1", "mark", EARLY, ""),
    ("00000000000000b2", "note", NEVER, 'Ünïcode; "quoted", and a\nsecond line.'),
    ("00000000000000b3", "quote", RESULTS, ""),
    ("00000000000000b4", "mark", LOST, ""),
)


def shelved(tmp_path: Path) -> dict[str, Any]:
    shelf = Shelf(tmp_path / "shelf")
    sleep = shelf.sleep()
    rest = upload(shelf.client, REST_MD.encode("utf-8"), "rest.md")["id"]
    job = shelf.client.post(
        "/api/v1/jobs", json={"kind": "audio", "document": rest, "settings": {}}
    )
    assert wait(shelf.client, job.json()["id"])["state"] == "done"
    shelf.captured(rest, [entry(*c) for c in REST_CAPTURES])
    other = shelf.made(pdf_bytes("Work came early. Rest came never."), "other.pdf")
    (shelf.work(other) / "captures.json").write_text("{broken", encoding="utf-8")
    keys = {"sleep": sleep, "rest": rest, "other": other}
    for n, key in enumerate((sleep, rest, other)):  # a second apart: the order can't tie
        shelf.dated(key, 1_700_000_000 + n)
    return {
        "shelf": shelf,
        "client": shelf.client,
        **keys,
        "tmp": tmp_path,
        "files": {key: (shelf.work(key) / "captures.json").read_bytes() for key in keys.values()},
    }


@pytest.fixture
def shelf(tmp_path: Path) -> dict[str, Any]:
    return shelved(tmp_path)


# ---- the files, as they are today -------------------------------------------------------------

WHOLE_MD = "".join(f"> {line}\n" for line in LONG)  # each printed line quoted
WHOLE_RIS = "".join(f" {line}\r\n" for line in LONG)  # each a continuation line
WHOLE_CSV = '"' + "\n".join(LONG) + '"'

REST_MD_FILE = (
    "# rest.md\n\n"
    "## Quote\n\n> Results\n\n"
    '## Note\n\n> Rest came never.\n\nÜnïcode; "quoted", and a\nsecond line.\n\n'
    "## Mark\n\n> Work came early.\n\n"
    "## Mark\n\n> Not in here.\n"
)
SLEEP_MD_FILE = (
    "# sleep.pdf\n\n"
    "## Quote · p. 1\n\n> Sleep came late on the first night.\n\n"
    "## Mark · p. 1\n\n> Sleep came late on the first night.\n\n"
    f"## Note · p. 2\n\n{WHOLE_MD}\n=1+1, ask Sam.\n\n"
    f"## Mark · p. 2\n\n{WHOLE_MD}\n"
    "## Quote · p. 2\n\n> We measured reaction times twice.\n\n"
    "## Note\n\n> Not in here.\n\nStill mine.\n"
)
SLEEP_MD_GERMAN = (
    "# sleep.pdf\n\n"
    "## Zitat · S. 1\n\n> Sleep came late on the first night.\n\n"
    "## Marke · S. 1\n\n> Sleep came late on the first night.\n\n"
    f"## Notiz · S. 2\n\n{WHOLE_MD}\n=1+1, ask Sam.\n\n"
    f"## Marke · S. 2\n\n{WHOLE_MD}\n"
    "## Zitat · S. 2\n\n> We measured reaction times twice.\n\n"
    "## Notiz\n\n> Not in here.\n\nStill mine.\n"
)

REST_RIS = (
    "TY  - GEN\r\nTI  - rest.md\r\nAU  - Ada Lovelace\r\nPY  - 2019\r\nDO  - 10.1234/abcd.5678\r\n"
    "N1  - Quote\r\n Results\r\n"
    'N1  - Note\r\n Rest came never.\r\n \r\n Ünïcode; "quoted", and a\r\n second line.\r\n'
    "N1  - Mark\r\n Work came early.\r\n"
    "N1  - Mark\r\n Not in here.\r\n"
    "ER  - \r\n"
)
SLEEP_RIS = (
    "TY  - GEN\r\nTI  - sleep.pdf\r\n"  # a PDF's date is the file's: no PY
    "N1  - Quote · p. 1\r\n Sleep came late on the first night.\r\n"
    "N1  - Mark · p. 1\r\n Sleep came late on the first night.\r\n"
    f"N1  - Note · p. 2\r\n{WHOLE_RIS} \r\n =1+1, ask Sam.\r\n"
    f"N1  - Mark · p. 2\r\n{WHOLE_RIS}"
    "N1  - Quote · p. 2\r\n We measured reaction times twice.\r\n"
    "N1  - Note\r\n Not in here.\r\n \r\n Still mine.\r\n"
    "ER  - \r\n"
)
SLEEP_RIS_GERMAN = (
    SLEEP_RIS.replace("Quote · p.", "Zitat · S.")
    .replace("Mark · p.", "Marke · S.")
    .replace("Note · p.", "Notiz · S.")
    .replace("N1  - Note\r\n", "N1  - Notiz\r\n")
)

CSV_HEAD = "﻿document,type,page,sentence,text\r\n"  # the mark Excel needs for umlauts
REST_CSV = (
    "rest.md,quote,,Results,\r\n"
    'rest.md,note,,Rest came never.,"Ünïcode; ""quoted"", and a\nsecond line."\r\n'
    "rest.md,mark,,Work came early.,\r\n"
    "rest.md,mark,,Not in here.,\r\n"
)
SLEEP_CSV = (
    "sleep.pdf,quote,1,Sleep came late on the first night.,\r\n"
    "sleep.pdf,mark,1,Sleep came late on the first night.,\r\n"
    f'sleep.pdf,note,2,{WHOLE_CSV},"\'=1+1, ask Sam."\r\n'  # a formula start is guarded
    f"sleep.pdf,mark,2,{WHOLE_CSV},\r\n"
    "sleep.pdf,quote,2,We measured reaction times twice.,\r\n"
    "sleep.pdf,note,,Not in here.,Still mine.\r\n"
)

EVERY = {
    "md": f"{REST_MD_FILE}\n{SLEEP_MD_FILE}",
    "ris": f"{REST_RIS}\r\n{SLEEP_RIS}",
    "csv": CSV_HEAD + REST_CSV + SLEEP_CSV,
}


def export(shelf: dict[str, Any], folder: str, **body: Any) -> tuple[int, dict[str, Any]]:
    where = shelf["tmp"] / folder
    where.mkdir(exist_ok=True)
    answer = shelf["client"].post("/api/v1/captures/export", json={"folder": str(where), **body})
    return answer.status_code, answer.json()


def written(shelf: dict[str, Any], folder: str) -> dict[str, str]:
    """Every file in the folder by name, as text with its line ends as they are."""
    return {
        path.name: path.read_bytes().decode("utf-8") for path in (shelf["tmp"] / folder).iterdir()
    }


def saved(shelf: dict[str, Any], folder: str, name: str, count: int) -> dict[str, Any]:
    where = shelf["tmp"] / folder
    return {"file": name, "folder": str(where), "path": str(where / name), "count": count}


def test_every_document_in_each_format(shelf: dict[str, Any]) -> None:
    for form, text in EVERY.items():
        got = export(shelf, "every", format=form)
        assert got == (201, saved(shelf, "every", f"Captures.{form}", 10)), form
        download = shelf["client"].get("/api/v1/captures/file", params={"format": form})
        assert download.status_code == 200
        assert download.content == text.encode("utf-8"), form
    assert written(shelf, "every") == {f"Captures.{form}": text for form, text in EVERY.items()}
    copy = shelf["client"].get("/api/v1/captures/markdown")
    assert (copy.status_code, copy.json()) == (200, {"text": EVERY["md"], "count": 10})
    for key in ("sleep", "rest", "other"):
        assert (shelf["shelf"].work(shelf[key]) / "captures.json").read_bytes() == shelf["files"][
            shelf[key]
        ]


def test_one_document_names_the_file_after_its_title(shelf: dict[str, Any]) -> None:
    """The Library's title: the file's name, also for a Markdown file that states another."""
    for key, files, count in (
        ("sleep", (SLEEP_MD_FILE, SLEEP_RIS, CSV_HEAD + SLEEP_CSV), 6),
        ("rest", (REST_MD_FILE, REST_RIS, CSV_HEAD + REST_CSV), 4),
    ):
        name = "sleep.pdf" if key == "sleep" else "rest.md"
        for form, text in zip(("md", "ris", "csv"), files, strict=True):
            got = export(shelf, key, format=form, document=shelf[key])
            assert got == (201, saved(shelf, key, f"{name}.{form}", count)), (key, form)
            assert written(shelf, key)[f"{name}.{form}"] == text, (key, form)


def test_the_german_headings_and_file_name(shelf: dict[str, Any]) -> None:
    """The headings take the page's language; the CSV's type column stays data."""
    shelf["client"].cookies.set("sci2audio-language", "de")
    for form, text in (("md", SLEEP_MD_GERMAN), ("ris", SLEEP_RIS_GERMAN)):
        got = export(shelf, "de", format=form, document=shelf["sleep"])
        assert got == (201, saved(shelf, "de", f"sleep.pdf.{form}", 6)), form
        assert written(shelf, "de")[f"sleep.pdf.{form}"] == text
    notes = export(shelf, "notes", format="csv", type="note")
    assert notes == (201, saved(shelf, "notes", "Fundstücke.csv", 3))
    assert written(shelf, "notes") == {
        "Fundstücke.csv": CSV_HEAD
        + 'rest.md,note,,Rest came never.,"Ünïcode; ""quoted"", and a\nsecond line."\r\n'
        + f'sleep.pdf,note,2,{WHOLE_CSV},"\'=1+1, ask Sam."\r\n'
        + "sleep.pdf,note,,Not in here.,Still mine.\r\n"
    }


def test_a_document_whose_captures_cannot_be_read_has_nothing_to_save(
    shelf: dict[str, Any],
) -> None:
    other = shelf["other"]
    got = export(shelf, "other", format="csv", document=other)
    assert got == (
        422,
        {"error": "export-empty", "message": "no captures are shown, so there is nothing to save"},
    )
    assert written(shelf, "other") == {}
    copy = shelf["client"].get("/api/v1/captures/markdown", params={"document": other})
    assert (copy.status_code, copy.json()) == (
        422,
        {"error": "export-empty", "message": "no captures are shown, so there is nothing to copy"},
    )
    assert (shelf["shelf"].work(other) / "captures.json").read_bytes() == b"{broken"


def test_a_prepared_document_is_titled_as_it_states(shelf: dict[str, Any]) -> None:
    """After its script job rest.md has `about.json`: the Captures page and the files take
    its title and authors; sleep.pdf, not prepared, keeps its file's name beside it."""
    shelf["shelf"].prepared(shelf["rest"])
    rest = group_shows(shelf["shelf"].captures_page(), shelf["rest"])
    assert rest is not None
    assert (rest["title"], rest["count"]) == ("Rest and Work", "Ada Lovelace · 4 captures")
    got = export(shelf, "prepared", format="md", document=shelf["rest"])
    assert got == (201, saved(shelf, "prepared", "Rest and Work.md", 4))
    assert written(shelf, "prepared")["Rest and Work.md"] == REST_MD_FILE.replace(
        "# rest.md\n", "# Rest and Work\n"
    )
    every = export(shelf, "every", format="ris")
    assert every == (201, saved(shelf, "every", "Captures.ris", 10))
    assert written(shelf, "every")["Captures.ris"] == EVERY["ris"].replace(
        "TI  - rest.md\r\n", "TI  - Rest and Work\r\n"
    )
    csv = export(shelf, "csv", format="csv")
    assert csv == (201, saved(shelf, "csv", "Captures.csv", 10))
    assert written(shelf, "csv")["Captures.csv"] == EVERY["csv"].replace(
        "\r\nrest.md,", "\r\nRest and Work,"
    )


# ---- the Captures page across documents --------------------------------------------------------


def shown_rows(root: Node) -> list[tuple[str | None, str | None]]:
    """The rows shown, each with its document and its id, in the page's order."""
    return [
        (row.attrs.get("data-document"), row.attrs.get("data-capture"))
        for row in root.all("capture-row")
        if not row.hidden
    ]


def kinds(root: Node) -> dict[str, str]:
    """The type filter's buttons and the number each shows."""
    return {
        b.attrs.get("data-kind") or "": b.one("num").text
        for b in root.one("cap-kinds").all(tag="button")
    }


def test_the_captures_page_lists_the_documents_in_order_and_filters_them(
    shelf: dict[str, Any],
) -> None:
    page, other, rest, sleep = (shelf[k] for k in ("shelf", "other", "rest", "sleep"))
    root = page.captures_page()
    groups = [g.attrs.get("data-document") for g in root.all("capture-group") if not g.hidden]
    assert groups == [other, rest, sleep]
    unread = keyless(group_shows(root, other), other)
    assert unread is not None
    assert (unread["off"], unread["title"], unread["count"], unread["rows"]) == (
        "unreadable",
        "other.pdf",
        "0 captures",
        [],
    )
    assert (group_shows(root, rest) or {})["count"] == "4 captures"
    every = [(rest, f"00000000000000b{n}") for n in (3, 2, 1, 4)] + [
        (sleep, f"00000000000000a{n}") for n in (6, 4, 3, 2, 1, 5)
    ]
    assert shown_rows(root) == every
    assert kinds(root) == {"all": "10", "note": "3", "quote": "3", "card": "0", "mark": "4"}
    summary = root.by_id("captures-summary")
    assert summary is not None
    assert summary.text == "10 captures from 2 documents"
    quotes = page.captures_page(type="quote")
    assert shown_rows(quotes) == [
        (rest, "00000000000000b3"),
        (sleep, "00000000000000a6"),
        (sleep, "00000000000000a1"),
    ]
    mine = page.captures_page(**{"from": rest})
    assert shown_rows(mine) == [r for r in every if r[0] == rest]
    assert kinds(mine) == {"all": "4", "note": "1", "quote": "1", "card": "0", "mark": "2"}
    both = page.captures_page(type="mark", **{"from": sleep})
    assert shown_rows(both) == [(sleep, "00000000000000a4"), (sleep, "00000000000000a2")]
    for key in (sleep, rest, other):
        assert (page.work(key) / "captures.json").read_bytes() == shelf["files"][key]
