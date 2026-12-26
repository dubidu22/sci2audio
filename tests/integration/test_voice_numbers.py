"""The English front end says every number (#2705). Nightly only; needs SCI2AUDIO_TEST_MODELS
(misaki's English front end needs the spaCy model in it)."""

from __future__ import annotations

import os
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from sci2audio.testing import no_network
from sci2audio.voices.download import KOKORO_REPO
from sci2audio.voices.english_tags import no_markup, sounding_pipeline
from sci2audio.voices.runtime import prepare_environment

FRAMES = (
    "The value {} fell",
    "It was {} points",
    "from {} to 5",
    "({} points)",
    "equals {},",
    "fell to {}.",
)


@cache
def _sounds() -> Callable[[str], str]:
    folder = os.environ.get("SCI2AUDIO_TEST_MODELS")
    if not folder:
        pytest.skip("SCI2AUDIO_TEST_MODELS is not set (run tests/integration/prepare_models.py)")
    prepare_environment(Path(folder))
    with no_network():
        from kokoro import KPipeline

        pipeline: Any = KPipeline(lang_code="a", repo_id=KOKORO_REPO, model=False)
    g2p = sounding_pipeline(pipeline).g2p
    return lambda text: g2p(no_markup(text))[0]


@pytest.mark.slow
@pytest.mark.parametrize("frame", FRAMES)
def test_every_negative_whole_number_is_said(frame: str) -> None:
    sounds = _sounds()
    with no_network():
        unsaid = [
            number
            for number in range(1, 101)
            if "m\u02c8Inəs" not in sounds(frame.format(-number))
            or len(sounds(frame.format(-number))) <= len(sounds(frame.format(number)))
        ]
    assert unsaid == []


@pytest.mark.slow
@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("We used Davinci-003, Davinci-002, Curie-001, Babbage-001 here.", "w\u02c8ʌn"),
        ("The mean [0.5](2) here.", "t\u02c8u"),
        ("The runtime is O(N3|N|3 + |N|4), where N is", "pl\u02c8ʌs"),
    ],
)
def test_a_number_or_sign_beside_punctuation_is_said(text: str, said: str) -> None:
    with no_network():
        assert said in _sounds()(text)
