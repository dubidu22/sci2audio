"""Capturing off, pinned before #1540 maps its reasons in one place (#1541): each reason a
document takes no captures, with the file it names, on the Listen page and on the Captures
page, in English and German, and what the capture routes and the exports answer then.

The reasons: v1.3 markers the carry-over refused (#475), markers whose carry-over could not
be written (#910), and a captures file that can't be read, as a file this version refuses
and as a file the system refuses to read (an OSError). Paths are written with `<work>` for
the document's working folder. No page, answer or export writes, renames or removes either
file.
"""

from __future__ import annotations

import errno
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from test_captures_pinned import Shelf, chapter_shows, group_shows, listen_shows, player_data
from web_helpers import markers_text, offline  # noqa: F401

from sci2audio.app import files

pytestmark = pytest.mark.usefixtures("offline")

CAPTURES, MARKERS = "captures.json", "markers.json"
WORK = "<work>"


def full_disk_while_carrying_over(monkeypatch: pytest.MonkeyPatch) -> None:
    """The carry-over's write of captures.json meets a full disk (#910), as in
    `test_web_captures_api`: the one private name these pins reach, in `app.files`, which
    #1540 leaves alone."""

    def full(partial: Path, content: str | bytes) -> None:
        partial.write_bytes(b"")
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(files, "_write_partial", full)


def markers_refused(work: Path, key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    (work / MARKERS).write_text('{"a person\'s": "markers"}', encoding="utf-8")


def carry_over_unsaved(work: Path, key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    (work / MARKERS).write_text(markers_text(key, []), encoding="utf-8")
    full_disk_while_carrying_over(monkeypatch)


def captures_refused(work: Path, key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    (work / CAPTURES).write_text("{broken", encoding="utf-8")


def captures_not_read(work: Path, key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    (work / CAPTURES).write_text('{"captures": []}', encoding="utf-8")
    (work / CAPTURES).chmod(0)


NO_READING = pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="a file no one may read: not on Windows, and root reads it",
)

# what the Listen page and the Captures page say, by reason and language
LISTEN_SAYS = {
    ("markers", "en"): "Your markers from an earlier version could not be carried over, so "
    "nothing can be captured here. The file is left as it is: <work>/markers.json",
    ("markers", "de"): "Ihre Markierungen aus einer früheren Version ließen sich nicht "
    "übernehmen, daher lässt sich hier nichts festhalten. Die Datei bleibt, wie sie ist: "
    "<work>/markers.json",
    ("unsaved", "en"): "Your markers from an earlier version could not be saved as captures, "
    "so nothing can be captured here. Your markers file is unchanged: <work>/markers.json",
    ("unsaved", "de"): "Ihre Markierungen aus einer früheren Version ließen sich nicht als "
    "Fundstücke speichern, daher lässt sich hier nichts festhalten. Die Datei der "
    "Markierungen bleibt unverändert: <work>/markers.json",
    ("unreadable", "en"): "Your captures could not be read, so nothing can be captured here. "
    "The file is left as it is: <work>/captures.json",
    ("unreadable", "de"): "Ihre Fundstücke ließen sich nicht lesen, daher lässt sich hier "
    "nichts festhalten. Die Datei bleibt, wie sie ist: <work>/captures.json",
}
PAGE_SAYS = {
    ("markers", "en"): "The markers of this document from an earlier version could not be "
    "carried over, so none are shown. The file is left as it is: <work>/markers.json",
    ("markers", "de"): "Die Markierungen dieses Dokuments aus einer früheren Version ließen "
    "sich nicht übernehmen, daher wird keine gezeigt. Die Datei bleibt, wie sie ist: "
    "<work>/markers.json",
    ("unsaved", "en"): "The markers of this document from an earlier version could not be "
    "saved as captures, so none are shown. The markers file is unchanged: <work>/markers.json",
    ("unsaved", "de"): "Die Markierungen dieses Dokuments aus einer früheren Version ließen "
    "sich nicht als Fundstücke speichern, daher wird keine gezeigt. Die Datei der "
    "Markierungen bleibt unverändert: <work>/markers.json",
    ("unreadable", "en"): "The captures of this document could not be read, so none are "
    "shown. The file is left as it is: <work>/captures.json",
    ("unreadable", "de"): "Die Fundstücke dieses Dokuments ließen sich nicht lesen, daher "
    "wird keines gezeigt. Die Datei bleibt, wie sie ist: <work>/captures.json",
}
SUMMARY = {"en": "0 captures from 0 documents", "de": "0 Fundstücke aus 0 Dokumenten"}
COUNT = {"en": "0 captures", "de": "0 Fundstücke"}


def error(kind: str, message: str) -> dict[str, str]:
    return {"error": kind, "message": message}


NOT_CARRIED = error("markers-not-carried", "<work>/markers.json can't be read: not a markers file")
FULL_DISK = error("captures-not-saved", "the captures could not be saved: No space left on device")
BROKEN = error(
    "captures-unreadable",
    "<work>/captures.json can't be read: "
    "Expecting property name enclosed in double quotes: line 1 column 2 (char 1)",
)
DENIED = error("captures-not-saved", "the captures could not be saved: Permission denied")
EXPIRED = error("undo-expired", "the capture can no longer be put back")


Making = Callable[[Path, str, pytest.MonkeyPatch], None]

# each situation: how it is made, the reason the pages give, the file they name, and what
# adding, changing a note, removing and Undo answer
SITUATIONS = [
    pytest.param(
        markers_refused,
        "markers",
        MARKERS,
        [(409, NOT_CARRIED)] * 3 + [(410, EXPIRED)],
        id="markers-waiting",
    ),
    pytest.param(
        carry_over_unsaved,
        "unsaved",
        MARKERS,
        [(503, FULL_DISK)] * 3 + [(410, EXPIRED)],
        id="carry-over-unsaved",
    ),
    pytest.param(
        captures_refused,
        "unreadable",
        CAPTURES,
        [(409, BROKEN)] * 3 + [(410, EXPIRED)],
        id="captures-unreadable",
    ),
    pytest.param(
        captures_not_read,
        "unreadable",
        CAPTURES,
        [(503, DENIED)] * 3 + [(410, EXPIRED)],
        id="captures-oserror",
        marks=NO_READING,
    ),
]


def on_disk(work: Path) -> dict[str, Any]:
    """The two files as they are: there or not, their size and time, and their bytes when
    they can be read; and whether a partial write was left beside them."""
    found: dict[str, Any] = {}
    for name in (CAPTURES, MARKERS):
        path = work / name
        if not path.exists():
            found[name] = None
            continue
        stat = path.stat()
        readable = os.access(path, os.R_OK)
        found[name] = (stat.st_size, stat.st_mtime_ns, path.read_bytes() if readable else None)
    found["partial"] = sorted(p.name for p in work.iterdir() if p.name.endswith(".partial"))
    return found


def worked(value: Any, work: Path) -> Any:
    """`value` with the working folder written as WORK, a file in it after a forward slash."""
    if isinstance(value, str):
        # Windows names the file after a backslash, and the pins hold one spelling for every system
        return value.replace(str(work) + os.sep, WORK + "/").replace(str(work), WORK)
    if isinstance(value, dict):
        return {k: worked(v, work) for k, v in value.items()}
    if isinstance(value, list):
        return [worked(v, work) for v in value]
    return value


@pytest.mark.parametrize(("making", "reason", "named", "answers"), SITUATIONS)
def test_capturing_off_names_its_reason_and_file_and_writes_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    making: Making,
    reason: str,
    named: str,
    answers: list[tuple[int, dict[str, str]]],
) -> None:
    shelf = Shelf(tmp_path)
    key = shelf.sleep()
    work = shelf.work(key)
    stamp = player_data(shelf.listen(key))["audiobook"]
    (work / CAPTURES).unlink()
    making(work, key, monkeypatch)
    before = on_disk(work)
    try:
        for language in ("en", "de"):
            shelf.client.cookies.set("sci2audio-language", language)
            assert worked(listen_shows(shelf, key), work) == {
                "captures": [],
                "captures_off": reason,
                "captures_file": f"{WORK}/{named}",
                "tab": "Captures (0)" if language == "en" else "Fundstücke (0)",
                "notice": LISTEN_SAYS[reason, language],
            }
            assert worked(chapter_shows(shelf, key, 1), work) == {
                "captures": [],
                "captures_off": reason,
                "captures_file": f"{WORK}/{named}",
            }
            root = shelf.captures_page()
            assert worked(group_shows(root, key), work) == {
                "hidden": False,
                "off": reason,
                "title": "sleep.pdf",
                "count": COUNT[language],
                "notice": PAGE_SAYS[reason, language],
                "rows": [],
            }
            summary = root.by_id("captures-summary")
            assert summary is not None
            assert summary.text == SUMMARY[language]
        client, url = shelf.client, f"/api/v1/documents/{key}/captures"
        got = [
            client.post(url, json={"type": "mark", "chunk": 0, "audiobook": stamp}),
            client.patch(f"{url}/00000000000000a3", json={"text": "x"}),
            client.delete(f"{url}/00000000000000a3"),
            client.post(f"{url}/00000000000000a3/restore"),
        ]
        assert [(a.status_code, worked(a.json(), work)) for a in got] == answers
        folder = tmp_path / "exports"
        folder.mkdir()
        empty = client.post("/api/v1/captures/export", json={"format": "md", "folder": str(folder)})
        assert (empty.status_code, empty.json()) == (
            422,
            error("export-empty", "no captures are shown, so there is nothing to save"),
        )
        assert list(folder.iterdir()) == []
        assert on_disk(work) == before
    finally:
        if (work / CAPTURES).exists():
            (work / CAPTURES).chmod(0o644)
