"""Audiobooks made with Skip silently (#2328), before a job can be asked for one (#2329):
the job's own steps and records, with the kinds skipped silently put in where a job setting
will put them."""

from __future__ import annotations

from functools import partial
from typing import Any

import pytest

from sci2audio.app import audio, job, reuse, script
from sci2audio.app.audiobook import Made
from sci2audio.app.settings import JobSettings, record_form
from sci2audio.textprep import Category, run_steps
from sci2audio.web import tasks


def make_silent(monkeypatch: pytest.MonkeyPatch, *kinds: Category) -> None:
    """Every job from here on skips `kinds` silently, and says so in `audio.json`, the
    made-with record and the web's note."""
    silent = frozenset(kinds)

    def form(settings: JobSettings) -> dict[str, Any]:
        return {**record_form(settings), "skipped_silently": sorted(map(str, silent))}

    monkeypatch.setattr(script, "run_steps", partial(run_steps, skipped_silently=silent))
    monkeypatch.setattr(job, "record_form", form)
    monkeypatch.setattr(audio, "record_form", form)
    monkeypatch.setattr(reuse, "settings_data", form)
    monkeypatch.setattr(tasks, "Made", partial(Made, skipped_silently=frozenset(map(str, silent))))
