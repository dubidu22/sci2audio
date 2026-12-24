"""No test sees the person's own app data (#2583): a Mac with the Qwen voices installed
failed four fast tests that CI, without voices, passed. The folders are compared by name, so
these tests fail on every computer, voices or not, when a test run would see the real ones."""

import os
from pathlib import Path

import platformdirs
import pytest

from sci2audio.app import config
from sci2audio.voices import VOICES, qwen
from sci2audio.web import config as web_config

# the class still answers with the real folders: tests/conftest.py replaces the functions
REAL = platformdirs.PlatformDirs("sci2audio", appauthor=False, roaming=True)
LOCAL = platformdirs.PlatformDirs("sci2audio", appauthor=False)
OWN = (
    REAL.user_config_path,
    REAL.user_data_path,
    LOCAL.user_data_path,
    LOCAL.user_cache_path,
    LOCAL.user_log_path,
    LOCAL.user_documents_path / "sci2audio",
)
SEEN = {
    "settings": config.default_config_file,
    "voices": config.default_models_folder,
    "projects": config.default_projects_root,
    "older projects": config.default_legacy_root,
    "log": web_config.app_log_file,
    "audiobooks": web_config.default_output_folder,
    "Qwen voices": lambda: qwen.DATA / "qwen",
    # what a program started by a test reads
    "Qwen voices of a child process": lambda: Path(os.environ["SCI2AUDIO_QWEN_HOME"]),
}


@pytest.mark.parametrize("name", SEEN)
def test_no_test_sees_the_persons_own_folder(name: str) -> None:
    path = SEEN[name]()
    assert path.is_absolute()
    assert not [own for own in OWN if path.is_relative_to(own)]


def test_the_voices_of_this_computer_are_not_among_the_voices_of_a_test() -> None:
    assert not {voice.id for voice in qwen.QWEN} & {voice.id for voice in VOICES}
