"""The one start-up function of the voices (F-15, VA-04)."""

from __future__ import annotations

import os
import sys
import tomllib
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from voice_fakes import isolate_environment

from sci2audio.voices import prepare_environment


def test_sets_mps_fallback_and_hugging_face_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    isolate_environment(monkeypatch)
    monkeypatch.setenv("HF_HUB_OFFLINE", "0")
    prepare_environment()
    assert os.environ["PYTORCH_ENABLE_MPS_FALLBACK"] == "1"
    assert os.environ["HF_HUB_OFFLINE"] == "1"


def test_adds_the_spacy_folder_to_the_end_of_the_path_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    isolate_environment(monkeypatch)
    before = list(sys.path)
    prepare_environment(tmp_path)
    prepare_environment(tmp_path)
    folder = str(tmp_path / "spacy" / "en_core_web_sm-3.8.0")
    # At the end, so a user-writable folder can never shadow the standard library.
    assert sys.path == [*before, folder]


def test_a_new_installation_gets_a_torch_the_english_voice_loads_with() -> None:
    """#3004: torch 2.16 took out `torch.jit.script`. uv.lock holds an older one, so only the
    bound of the package keeps a new installation from it."""
    text = (Path(__file__).parents[2] / "pyproject.toml").read_text(encoding="utf-8")
    needed = [Requirement(line) for line in tomllib.loads(text)["project"]["dependencies"]]
    (torch,) = [one for one in needed if one.name == "torch"]
    assert "2.15.0" in torch.specifier
    assert "2.16.0" not in torch.specifier


def test_spacy_starts_with_the_plugins_that_are_installed() -> None:
    """misaki brings a spaCy plugin that nothing here uses, and spaCy imports every plugin
    when it starts: one that cannot be imported takes the English voices with it (#3004)."""
    import spacy

    assert [token.text for token in spacy.blank("en")("It works.")] == ["It", "works", "."]
