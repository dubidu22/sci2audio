"""The pause after a caption label printed on a line of its own is heard as long as the colon
pause after "Table 2:", with the real voices (#1792). Nightly.

Needs the voice files fetched by `prepare_models.py` (SCI2AUDIO_TEST_MODELS). Every audio job
runs with the network blocked. The captions are our own, written for #1792.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from test_joined_sentences import RATE, STEP, decoded
from test_voice_kokoro import models_dir

import sci2audio.app.audio as audio_job
from sci2audio.app import JobSettings, kokoro_voice, run_audio_job
from sci2audio.core import Block, BlockKind
from sci2audio.output import OutputSettings, read_readalong
from sci2audio.testing import make_document, no_network

# the colon's own pause, the label's and the slack the ruling of #1792 allows between them
LIMIT = 0.1

# a caption printed "Table 2: title" and one printed "TABLE I" over the same title, per language
CAPTIONS = {
    "en": (
        ("Table 2: Heading Numbers in Three Common Styles", "Table 2"),
        ("TABLE I\nHeading Numbers in Three Common Styles", "TABLE I"),
    ),
    "de": (
        ("Tabelle 2: Mittlere Werte der drei Gruppen", "Tabelle 2"),
        ("Tabelle 2\nMittlere Werte der drei Gruppen", "Tabelle 2"),
    ),
}


def longest_quiet(samples: np.ndarray) -> float:
    """Seconds of the longest quiet stretch inside the samples, their own edge silence left
    out: 10 ms steps 45 dB under their loudest, as `test_joined_sentences` measures a cut."""
    steps = len(samples) // STEP
    loudest = np.abs(samples[: steps * STEP].reshape(steps, STEP)).max(axis=1)
    loud = loudest >= int(loudest.max()) * 10 ** (-45 / 20)
    inside = np.flatnonzero(loud)
    longest = run = 0
    for step_is_loud in loud[inside[0] : inside[-1] + 1]:
        run = 0 if step_is_loud else run + 1
        longest = max(longest, run)
    return longest * STEP / RATE


@pytest.mark.slow
@pytest.mark.parametrize("language", ["en", "de"])
def test_the_pause_after_a_label_on_its_own_line_is_the_colon_pause(
    language: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    colon, alone = CAPTIONS[language]
    document = make_document(
        [Block(BlockKind.CAPTION, text, label=label) for text, label in (colon, alone)], language
    )
    monkeypatch.setattr(audio_job, "read_document", lambda *args, **kwargs: document)
    source = tmp_path / "test.txt"
    source.write_text("captions\n", encoding="utf-8")
    settings = JobSettings(language=language, output_folder=tmp_path / "out")
    with no_network():
        job = run_audio_job(
            source,
            settings,
            tmp_path / "work",
            voice=kokoro_voice(models_dir()),
            output_settings=OutputSettings(m4b=True),
        )
    assert job.written.m4b is not None
    samples = decoded(job.written.m4b)
    chunks = read_readalong(job.written.readalong).chunks
    gaps = []
    for block in (0, 1):
        own = [chunk for chunk in chunks if chunk.span.block == block]
        gaps.append(longest_quiet(samples[round(own[0].start * RATE) : round(own[-1].end * RATE)]))
    print(f"{language}: after the colon {gaps[0]:.3f} s, after the label alone {gaps[1]:.3f} s")
    assert abs(gaps[1] - gaps[0]) < LIMIT, gaps
