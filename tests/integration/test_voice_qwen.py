"""Optional Apple silicon voice pack (#2572). Requires the operator's own references:
`SCI2AUDIO_TEST_QWEN` names their folder, `qwen` in the app's data folder; no test looks there
unasked (#2583)."""

import os
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from test_voice_kokoro import assert_spoken_whole, wav_params
from test_voice_kokoro_german import SENTENCES, heard, recogniser

from sci2audio.app.voice import kokoro_voice
from sci2audio.testing import no_network
from sci2audio.voices import EngineSession, qwen, speak_to_wav

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def session(tmp_path_factory: pytest.TempPathFactory) -> Iterator[EngineSession]:
    folder = os.environ.get("SCI2AUDIO_TEST_QWEN")
    if not folder:
        pytest.skip("SCI2AUDIO_TEST_QWEN is not set (the folder of the local Qwen voices)")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SCI2AUDIO_QWEN_HOME", folder)
        assert qwen.home(), f"no complete Qwen voices for Apple silicon in {folder}"
        engine = kokoro_voice(tmp_path_factory.mktemp("models")).make()
        speaker = engine.createSession()
        try:
            yield speaker
        finally:
            speaker.dispose()
            engine.dispose()


@pytest.mark.parametrize("voice_id", ["qwen_f1", "qwen_m2"])
def test_wav_at_requested_speed(session: EngineSession, tmp_path: Path, voice_id: str) -> None:
    with no_network():
        original = speak_to_wav(session, SENTENCES[0], voice_id, tmp_path / "original.wav")
        path = tmp_path / "faster.wav"
        faster = speak_to_wav(session, SENTENCES[0], voice_id, path, speed=1.2)
    params, pcm = wav_params(path)
    assert (params.nchannels, params.sampwidth, params.framerate) == (1, 2, 24000)
    assert 1.0 < faster < original
    assert np.abs(pcm).max() > 1000


@pytest.mark.parametrize("voice_id", ["qwen_f1", "qwen_m2"])
def test_german_round_trip(session: EngineSession, tmp_path: Path, voice_id: str) -> None:
    model = recogniser()
    sentence = SENTENCES[4]
    with no_network():
        path = tmp_path / "speech.wav"
        speak_to_wav(session, sentence, voice_id, path)
        assert_spoken_whole(sentence, heard(model, path), r"[a-zäöüß0-9]+", 0.15)
