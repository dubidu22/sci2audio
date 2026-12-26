"""No letter of a name or a formula is said as its code number (#2707). Nightly only; English
needs SCI2AUDIO_TEST_MODELS (misaki's English front end needs the spaCy model in it)."""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from sci2audio.testing import no_network
from sci2audio.voices.download import KOKORO_REPO
from sci2audio.voices.espeak import espeak_g2p
from sci2audio.voices.letters import known_letters
from sci2audio.voices.runtime import prepare_environment

RANGES = ((0x00C0, 0x0250), (0x0370, 0x0400), (0x1E00, 0x1F00))
# espeak-ng's "letter" and "Buchstabe" (or the English "letter" in a German accent), which it
# puts before a code number; stress marks aside
CODE_NUMBER = re.compile("l\\u025bT\\u0259\\u0279|bu\\u02d0x\\u0283t\\u0251\\u02d0b")
MARKS = re.compile("[\\u02c8\\u02cc]")


def _english() -> Callable[[str], str]:
    folder = os.environ.get("SCI2AUDIO_TEST_MODELS")
    if not folder:
        pytest.skip("SCI2AUDIO_TEST_MODELS is not set (run tests/integration/prepare_models.py)")
    prepare_environment(Path(folder))
    from kokoro import KPipeline

    pipeline: Any = KPipeline(lang_code="a", repo_id=KOKORO_REPO, model=False)
    return lambda text: pipeline.g2p(text)[0]


def _german() -> Callable[[str], str]:
    g2p = espeak_g2p("de")
    return lambda text: g2p(text)[0] or ""


@pytest.mark.slow
@pytest.mark.parametrize("front_end", [_english, _german])
def test_a_folded_letter_is_never_said_as_a_code_number(
    front_end: Callable[[], Callable[[str], str]],
) -> None:
    with no_network():
        sounds = front_end()
        letters = [chr(code) for start, stop in RANGES for code in range(start, stop)]
        folded = [letter for letter in letters if known_letters(letter) != letter]
        assert len(folded) > 400
        said = {letter: MARKS.sub("", sounds(known_letters(letter))) for letter in folded}
        assert [letter for letter in folded if CODE_NUMBER.search(said[letter])] == []
