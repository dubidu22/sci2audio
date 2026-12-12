"""A sci2audio version as numbers: the update check compares the latest release with the
running version by them, and a book's record with the running version (#2346). Kept apart
from `updates` so reading a book's record loads no network library."""

from __future__ import annotations

import re

# ASCII digits only (other scripts' digits make no version); six digits bound the numbers
VERSION = re.compile(r"([0-9]{1,6})\.([0-9]{1,6})\.([0-9]{1,6})")

Version = tuple[int, int, int]


def version_of(text: str) -> Version | None:
    """The X.Y.Z that `text` starts with, as numbers; None if it starts with none."""
    found = VERSION.match(text)
    if found is None:
        return None
    major, minor, patch = (int(part) for part in found.groups())
    return (major, minor, patch)
