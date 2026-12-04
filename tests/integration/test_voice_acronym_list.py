"""Every entry of the acronyms step's pronunciation list against the voice's own front end
(#346, #1704). Nightly only; English needs SCI2AUDIO_TEST_MODELS like the other voice tests
(misaki's English front end needs the spaCy model in it).

- a `[said]` entry: the printed form is spelled, its spelling is said as a word;
- a `[spelled]` entry: the printed form is said as a word, the dotted form the step writes
  is spelled.

So a voice release that changes how it says an entry fails here, and the entry is looked at
again. Measured on 4 Dec 2026 (misaki 0.9.4, espeak-ng through espeakng-loader): see #1701
and #1704.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from sci2audio.testing import no_network
from sci2audio.textprep.acronyms import dotted
from sci2audio.textprep.wordlists import acronym_list
from sci2audio.voices.download import KOKORO_REPO
from sci2audio.voices.espeak import espeak_g2p
from sci2audio.voices.letters import is_spelled
from sci2audio.voices.runtime import prepare_environment

LANGUAGES = ("en", "de")


def models_dir() -> Path:
    folder = os.environ.get("SCI2AUDIO_TEST_MODELS")
    if not folder:
        pytest.skip("SCI2AUDIO_TEST_MODELS is not set (run tests/integration/prepare_models.py)")
    return Path(folder)


class FrontEnd:
    """How a voice pronounces a text, and a word's letters said one by one."""

    def __init__(self, sounds: Callable[[str], str], letters: Callable[[str], str | None]):
        self.sounds = sounds
        self.letters = letters

    def spells(self, text: str, short: str) -> bool:
        return is_spelled(self.sounds(text), self.letters(short))


@cache
def _english() -> FrontEnd:
    prepare_environment(models_dir())
    with no_network():
        from kokoro import KPipeline

        pipeline: Any = KPipeline(lang_code="a", repo_id=KOKORO_REPO, model=False)
    g2p = pipeline.g2p
    return FrontEnd(lambda text: g2p(text)[0], lambda short: g2p.lexicon.get_NNP(short)[0])


@cache
def _german() -> FrontEnd:
    g2p = espeak_g2p("de")

    def sounds(text: str) -> str:
        return (g2p(text)[0] or "").strip()

    return FrontEnd(sounds, lambda short: sounds(" ".join(short)))


@pytest.fixture
def front_end(request: pytest.FixtureRequest) -> Iterator[FrontEnd]:
    language = request.param
    with no_network():
        yield _english() if language == "en" else _german()


def entries(table: str) -> list[Any]:
    return [
        pytest.param(language, short, id=f"{language}-{short}")
        for language in LANGUAGES
        for short in sorted(getattr(acronym_list(language), table))
    ]


@pytest.mark.slow
@pytest.mark.parametrize(("front_end", "short"), entries("said"), indirect=["front_end"])
def test_a_said_entry_is_spelled_as_printed_and_said_as_a_word_as_listed(
    front_end: FrontEnd, short: str, request: pytest.FixtureRequest
) -> None:
    language = request.node.callspec.params["front_end"]
    word = acronym_list(language).said[short]
    with no_network():
        assert front_end.spells(short, short), (short, front_end.sounds(short))
        assert not front_end.spells(word, short), (word, front_end.sounds(word))


@pytest.mark.slow
@pytest.mark.parametrize(("front_end", "short"), entries("spelled"), indirect=["front_end"])
def test_a_spelled_entry_is_said_as_a_word_without_the_guard_and_as_letters_with_it(
    front_end: FrontEnd, short: str
) -> None:
    with no_network():
        assert not front_end.spells(short, short), (short, front_end.sounds(short))
        assert front_end.spells(dotted(short), short), (
            dotted(short),
            front_end.sounds(dotted(short)),
        )
