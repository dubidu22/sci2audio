"""A test process's heap left out of the full collections of the plugin guard."""

from __future__ import annotations

import gc
from collections.abc import Iterator
from contextlib import contextmanager


@contextmanager
def heap_frozen() -> Iterator[None]:
    """Every guarded call ends in full collections, which scan every object the process
    holds: next to nothing in the app, but late in a test run what the whole suite left, and
    on a busy machine that took longer than the guard's 5 s (#2067, #2443, #2874). Frozen,
    what the process held before the block is left out of them; what the block makes is not."""
    gc.freeze()
    try:
        yield
    finally:
        gc.unfreeze()
