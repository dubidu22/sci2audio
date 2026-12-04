"""The library's count of a document's captures, for the removal box and the shelf
(`count_captures`, ADR-008 2.1 item 4, #396, #418), with nothing written.

v1.3 kept markers with an optional note in the web layer's own file `markers.json` in the
document's working folder (#474, D-722, D-728). The captures (#397) replace them, and the
carry-over (`app.captures`, #475) is the one reader of that file: while a document has no
`captures.json`, its markers are counted as a load would carry them over, so the two can
never judge one file in two ways (#887). Where a capture shows in an audiobook is
`app.placing`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sci2audio.app.captures import (
    CapturesBroken,
    MarkersNotCarried,
    peek_carry_over,
    read_captures,
)
from sci2audio.core import CaptureType


def count_captures(work: Path, document_id: str) -> dict[str, Any]:
    """The document's captures by type (`note`, `quote`, `card`, `mark`), for the removal box
    (ADR-008 2.1 item 4, #396), counted as the box is drawn: from `captures.json`, or,
    while there is none, the v1.3 markers as the carry-over (#475) would make them, with
    nothing written. `unread` names the file that is there but can't be used (`captures`
    or `markers`), else None: markers a load refuses to carry over are `markers` too.

    Not `peek_captures`: its OSError does not say which of the two files failed."""
    counts: dict[str, Any] = {**dict.fromkeys(CaptureType, 0), "unread": None}
    try:
        captures = read_captures(work, document_id)
    except (CapturesBroken, OSError):
        return counts | {"unread": "captures"}
    if captures is not None:  # markers.json is not read while captures.json is there
        return counts | captures.count()
    try:
        carried = peek_carry_over(work, document_id)
    except MarkersNotCarried:  # a CapturesBroken, so it is caught first
        return counts | {"unread": "markers"}
    except CapturesBroken:  # a captures.json put in place since, that can't be read
        return counts | {"unread": "captures"}
    except OSError:
        return counts | {"unread": "markers"}
    return counts if carried is None else counts | carried.count()
