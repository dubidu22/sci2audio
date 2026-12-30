"""Kokoro adapter on a fake pipeline: contract, voices, local files only (VA-01, VA-04)."""
# ruff: noqa: RUF001 (the texts hold the mathematical letters the voices make plain)

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from voice_fakes import (
    FakeFactory,
    FakeResult,
    fake_models_dir,
    isolate_environment,
    make_fake_engine,
)

from sci2audio.testing import check_voice_engine, no_network
from sci2audio.voices import (
    DEFAULT_VOICE,
    ENGLISH_VOICES,
    GERMAN_DEFAULT_VOICE,
    PCM_FLOAT32,
    SAMPLE_RATE,
    VOICES,
    AudioFormat,
    EngineError,
    InvalidInputError,
    ModelLoadError,
    ModelNotFoundError,
    ParameterValues,
    SynthesisRequest,
    VoiceSelection,
    create_kokoro_engine,
    download_plan,
    voice_pack,
)
from sci2audio.voices import espeak as espeak_module
from sci2audio.voices import kokoro_engine as kokoro_module
from sci2audio.voices.download import german_dir
from sci2audio.voices.kokoro_german import GermanPipeline
from sci2audio.voices.letters import (
    ENGLISH_GREEK,
    GERMAN_GREEK,
    greek_apart,
    known_letters,
    plain_letters,
)


def request(text: str, voice: str = DEFAULT_VOICE, **parameters: object) -> SynthesisRequest:
    return SynthesisRequest(
        text=text,
        voice=VoiceSelection("builtin", voice),
        parameters=ParameterValues(parameters),
        format=PCM_FLOAT32,
    )


def test_fake_kokoro_passes_the_conformance_suite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    check_voice_engine(lambda: make_fake_engine(tmp_path, monkeypatch))


def test_english_voices_are_28_and_all_downloaded() -> None:
    assert len(ENGLISH_VOICES) == 28
    assert {v.id[:2] for v in ENGLISH_VOICES} == {"af", "am", "bf", "bm"}
    assert DEFAULT_VOICE in {v.id for v in ENGLISH_VOICES}
    english = download_plan(["en"]).files
    downloaded = {Path(f.target).stem for f in english if "/voices/" in f.target}
    assert downloaded == {v.id for v in ENGLISH_VOICES}
    gb = {v.id for v in ENGLISH_VOICES if v.language == "en-GB"}
    assert gb == {v.id for v in ENGLISH_VOICES if v.id.startswith("b")}


def test_the_german_voice_is_listed_and_spoken_by_the_german_pipeline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#211: Thorsten speaks through pipeline 'd' with the voice file of the German pack."""
    factory = FakeFactory()
    engine = make_fake_engine(tmp_path, monkeypatch, factory)
    assert engine.listVoices() == VOICES
    thorsten = engine.listVoices()[-1]
    assert (thorsten.id, thorsten.language) == (GERMAN_DEFAULT_VOICE, "de-DE")
    assert voice_pack(GERMAN_DEFAULT_VOICE) == "de"
    assert {voice_pack(v.id) for v in ENGLISH_VOICES} == {"en"}
    engine.createSession().synthesize(request("Guten Tag.", GERMAN_DEFAULT_VOICE))
    call = factory.pipelines["d"].calls[-1]
    assert Path(call["voice"]) == german_dir(tmp_path) / "voices" / "thorsten.pt"
    assert set(factory.pipelines) == {"a", "d"}  # English preloaded, German on first use


def test_an_engine_with_only_the_german_pack_speaks_german(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-468: a job needs only its own pack; the English model is not loaded."""
    isolate_environment(monkeypatch)
    english = list(download_plan(["en"]).files)
    monkeypatch.setattr(kokoro_module, "missing_files", lambda models_dir, languages=None: english)
    factory = FakeFactory()
    engine = create_kokoro_engine(fake_models_dir(tmp_path), pipeline_factory=factory)
    assert factory.pipelines == {}  # the configured English pipeline is not preloaded
    engine.createSession().synthesize(request("Guten Tag.", GERMAN_DEFAULT_VOICE))
    assert set(factory.pipelines) == {"d"}


def test_a_missing_german_pack_is_reported_before_loading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    german = list(download_plan(["de"]).files)

    def missing(models_dir: Path, languages: tuple[str, ...] | None = None) -> list[object]:
        return german if languages is None or "de" in languages else []

    monkeypatch.setattr(kokoro_module, "missing_files", missing)
    make = kokoro_module._kokoro_pipeline_factory(tmp_path, "cpu")
    with no_network(), pytest.raises(ModelNotFoundError, match="German voice files are not"):
        make("d")


@pytest.mark.parametrize("lang_code", ["a", "b", "d"])
def test_a_too_long_espeak_path_fails_the_pipeline_with_a_model_load_error(
    lang_code: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#663: espeak-ng would exit the process; English and German both start it."""
    monkeypatch.setattr(kokoro_module, "missing_files", lambda models_dir, languages=None: [])
    monkeypatch.setattr(espeak_module, "wheel_data_path", lambda: "/" + "x" * 300)
    make = kokoro_module._kokoro_pipeline_factory(fake_models_dir(tmp_path), "cpu")
    with no_network(), pytest.raises(ModelLoadError, match="#663"):
        make(lang_code)


def test_voice_is_passed_as_a_local_file_never_a_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = FakeFactory()
    session = make_fake_engine(tmp_path, monkeypatch, factory).createSession()
    session.synthesize(request("Hello there.", "bm_george", speed=1.25))
    call = factory.pipelines["b"].calls[-1]
    assert Path(call["voice"]) == kokoro_module.kokoro_dir(tmp_path) / "voices" / "bm_george.pt"
    assert call["speed"] == 1.25
    assert call["split"] is None


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("where 2 𝑚 + 1 holds.", "where 2 m + 1 holds."),
        ("mit 5 𝑁 Proben.", "mit 5 N Proben."),
        ("𝐀 𝒃 𝓬 𝔡 𝕖 𝖿 𝗴 𝘩 𝙞 𝚓", "A b c d e f g h i j"),  # every maths alphabet
        ("5 𝛺 and 𝜇 and 𝟏𝟚", "5 Ω and μ and 12"),  # Greek letters and maths digits
        ("ℎ ℓ ℝ ℂ", "h l R C"),  # letterlike symbols that are one plain letter
        ("ℹ ™ ² ﬁ é Å 10 m", "ℹ ™ ² ﬁ é Å 10 m"),  # nothing else changes
    ],
)
def test_a_mathematical_letter_is_spoken_as_its_plain_letter(printed: str, spoken: str) -> None:
    """#1087: the script keeps a slanted maths letter after a number, so the voices make it
    a letter they can say, one character for one: no offset into the text moves."""
    assert plain_letters(printed) == spoken
    assert len(spoken) == len(printed)
    assert plain_letters(spoken) == spoken


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("Nguyễn and Phạm", "Nguyen and Pham"),
        ("Ḥusain, Kṛṣṇa, Țepeș", "Husain, Krsna, Tepes"),
        ("Qur\u02bean by \u02bfAl\u012b", "Qur'an by 'Al\u012b"),
        ("ϵ, ϕ, ϑ, ϱ, ϰ, ϖ", "ε, φ, θ, ρ, κ, π"),
        ("ẋ and ɇ and ƒ and ı", "x and e and f and i"),
        ("where 2 𝑚 holds", "where 2 m holds"),
        ("Müller, Dvořák, Łukasz, Erdoğan, Şen", "Müller, Dvořák, Łukasz, Erdoğan, Şen"),
        ("ε φ Σ ℏ ˆ → 5 % ß", "ε φ Σ ℏ ˆ → 5 % ß"),
    ],
)
def test_a_letter_no_voice_knows_is_spoken_as_the_one_it_knows(printed: str, spoken: str) -> None:
    """#2707: "ễ" was spoken "letter 1 E C 5", and its word letter by letter."""
    assert known_letters(printed) == spoken
    assert len(spoken) == len(printed)
    assert known_letters(spoken) == spoken


@pytest.mark.parametrize(
    ("printed", "english", "german"),
    [
        ("The ΔH and Δt.", "The Δ H and Δ t.", "The Delta H and Delta t."),
        ("2πr", "2π r", "2 Pi r"),
        ("αβ and αβγ", "α β and α β γ", "Alpha Beta and Alpha Beta Gamma"),
        ("ΔΔG", "Δ Δ G", "Delta Delta G"),
        ("NFκB, TNFα, Aβ42", "NF κ B, TNF α, A β42", "NF Kappa B, TNF Alpha, A Beta 42"),
        ("β1, η², χ, Ω", "β1, η², chi, Ω", "Beta 1, Eta², Chi, Omega"),
        ("α-Helix, β's", "α-Helix, β's", "Alpha-Helix, Beta's"),
        ("µ = 5 and 5 µF", "μ = 5 and 5 µF", "Mü = 5 and 5 µF"),
        # Greek words stay, their short ones too
        ("λόγος, ΛΟΓΟΣ and και", "λόγος, ΛΟΓΟΣ and και", "λόγος, ΛΟΓΟΣ and και"),
        ("ο λόγος με το νερό", "ο λόγος με το νερό", "ο λόγος με το νερό"),
        ("no Greek at all", "no Greek at all", "no Greek at all"),
    ],
)
def test_a_greek_letter_is_set_apart_from_another_letter(
    printed: str, english: str, german: str
) -> None:
    """#3100: "ΔH" was said "delta" and "2πr" "two pier"; in German "β" was "vita"."""
    assert greek_apart(printed, ENGLISH_GREEK) == english
    assert greek_apart(printed, GERMAN_GREEK) == german
    assert greek_apart(english, ENGLISH_GREEK) == english
    assert greek_apart(german, GERMAN_GREEK) == german


def test_both_voices_get_greek_letters_apart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = FakeFactory()
    session = make_fake_engine(tmp_path, monkeypatch, factory).createSession()
    session.synthesize(request("where ΔH holds.", DEFAULT_VOICE))
    assert factory.pipelines["a"].calls[-1]["text"] == "where Δ H holds."
    asked: list[str] = []

    def g2p(text: str) -> tuple[str, None]:
        asked.append(text)
        return "a", None

    GermanPipeline(model=SimpleNamespace(vocab={"a": 1}), g2p=g2p).sounds("mit ΔH und β.")
    assert asked == ["mit Delta H und Beta."]


@pytest.mark.parametrize(
    ("voice", "code", "parameters"),
    [
        (DEFAULT_VOICE, "a", {}),
        (GERMAN_DEFAULT_VOICE, "d", {}),
        (GERMAN_DEFAULT_VOICE, "d", {"letter_speed": 0.7}),
    ],
)
def test_both_voices_get_mathematical_letters_as_plain_ones(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    voice: str,
    code: str,
    parameters: dict[str, object],
) -> None:
    factory = FakeFactory()
    session = make_fake_engine(tmp_path, monkeypatch, factory).createSession()
    session.synthesize(request("where 2 𝑚 + 1 holds.", voice, **parameters))
    assert factory.pipelines[code].calls[-1]["text"] == "where 2 m + 1 holds."


def test_the_english_voice_spells_slowly_from_plain_letters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = make_fake_engine(tmp_path, monkeypatch).createSession()
    result = session.synthesize(request("with 5 𝑁 samples.", letter_speed=0.7))
    assert [token.text for token in result.segments[0].tokens] == ["with", "5", "N", "samples", "."]


def test_the_german_pipeline_phonemizes_plain_letters() -> None:
    asked: list[str] = []

    def g2p(text: str) -> tuple[str, None]:
        asked.append(text)
        return "a", None

    pipeline = GermanPipeline(model=SimpleNamespace(vocab={"a": 1}), g2p=g2p)
    assert pipeline.sounds("mit 5 𝑁 Proben.") == "a"
    assert asked == ["mit 5 N Proben."]


def test_one_pipeline_per_accent_made_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    factory = FakeFactory()
    made: list[str] = []

    def counting(lang_code: str) -> object:
        made.append(lang_code)
        return factory(lang_code)

    session = make_fake_engine(tmp_path, monkeypatch, counting).createSession()  # type: ignore[arg-type]
    for voice in ("af_heart", "am_michael", "bf_emma", "bm_lewis", "af_sky"):
        session.synthesize(request("Hi.", voice))
    assert made == ["a", "b"]


def test_audio_segments_and_token_timings_are_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = make_fake_engine(tmp_path, monkeypatch).createSession()
    result = session.synthesize(request("one two\n\nthree"))
    samples = np.frombuffer(result.data, dtype="<f4")
    assert result.sample_rate == SAMPLE_RATE
    assert result.duration.seconds == pytest.approx(len(samples) / SAMPLE_RATE)
    # the empty middle line has no audio and is skipped
    assert [s.graphemes for s in result.segments] == ["one two", "three"]
    assert [t.text for t in result.segments[0].tokens] == ["one", "two"]
    assert sum(len(s.audio) for s in result.segments) == len(result.data)


def test_text_without_sound_gives_empty_audio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def silent(lang_code: str) -> object:
        return lambda text, **kwargs: iter([FakeResult(graphemes=text, audio=None)])

    session = make_fake_engine(tmp_path, monkeypatch, silent).createSession()  # type: ignore[arg-type]
    result = session.synthesize(request("..."))
    assert result.data == b""
    assert result.duration.seconds == 0
    assert result.segments == ()


@pytest.mark.parametrize(
    ("req", "what"),
    [
        (request(""), "empty"),
        (request("Hi.", "zf_xiaoxiao"), "a Chinese voice is not offered (D-50)"),
        (request("Hi.", speed=0.49), "too slow"),
        (request("Hi.", speed=2.01), "too fast"),
        (request("Hi.", speed=None), "not a number"),
        (
            SynthesisRequest(
                "Hi.",
                VoiceSelection("builtin", DEFAULT_VOICE),
                ParameterValues(),
                AudioFormat("audio/mpeg", "mp3"),
            ),
            "another format",
        ),
    ],
)
def test_invalid_requests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, req: SynthesisRequest, what: str
) -> None:
    session = make_fake_engine(tmp_path, monkeypatch).createSession()
    with pytest.raises(InvalidInputError):
        session.synthesize(req)


def test_engine_failure_is_an_engine_error_and_the_session_survives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = FakeFactory()
    session = make_fake_engine(tmp_path, monkeypatch, factory).createSession()
    pipeline = factory.pipelines["a"]

    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("kernel exploded")

    monkeypatch.setattr(type(pipeline), "__call__", broken)
    with pytest.raises(EngineError, match="kernel exploded"):
        session.synthesize(request("Hi."))
    monkeypatch.undo()
    isolate_environment(monkeypatch)
    assert session.synthesize(request("Hi.")).data


def test_missing_voice_file_is_reported_not_downloaded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = make_fake_engine(tmp_path, monkeypatch).createSession()
    (kokoro_module.kokoro_dir(tmp_path) / "voices" / "af_bella.pt").unlink()
    with pytest.raises(ModelNotFoundError, match="af_bella"):
        session.synthesize(request("Hi.", "af_bella"))


def test_missing_files_stop_before_anything_loads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    isolate_environment(monkeypatch)

    def never(lang_code: str) -> None:
        raise AssertionError("no pipeline may be built without the files")

    with no_network(), pytest.raises(ModelNotFoundError, match="run the voice download"):
        create_kokoro_engine(tmp_path, pipeline_factory=never)


def test_missing_spacy_model_never_triggers_its_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import spacy
    import spacy.cli

    def no_download(*args: object, **kwargs: object) -> None:
        raise AssertionError("spacy.cli.download was called")

    monkeypatch.setattr(spacy.util, "is_package", lambda name: False)
    monkeypatch.setattr(spacy.cli, "download", no_download)
    # the English files are there (size check skipped), only the spaCy model is not; the
    # model loads when an English voice is first needed (#211), so ask for one
    monkeypatch.setattr(kokoro_module, "missing_files", lambda models_dir, languages=None: [])
    with no_network(), pytest.raises(ModelNotFoundError, match="en_core_web_sm"):
        kokoro_module._kokoro_pipeline_factory(tmp_path, "cpu")("a")


def test_creating_the_engine_runs_the_start_up_function(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_fake_engine(tmp_path, monkeypatch)
    assert os.environ["PYTORCH_ENABLE_MPS_FALLBACK"] == "1"
    assert os.environ["HF_HUB_OFFLINE"] == "1"
    assert sys.path[-1] == str(tmp_path / "spacy" / "en_core_web_sm-3.8.0")


def test_factory_error_becomes_engine_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(lang_code: str) -> None:
        raise OSError("weights unreadable")

    with pytest.raises(EngineError, match="Failed to create Kokoro engine: weights unreadable"):
        make_fake_engine(tmp_path, monkeypatch, broken)  # type: ignore[arg-type]


def test_importing_voices_does_not_import_torch_or_kokoro() -> None:
    code = (
        "import sys, sci2audio.voices, sci2audio.testing.voices; "
        "print(sorted(m for m in ('torch', 'kokoro', 'misaki', 'spacy') if m in sys.modules))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    ).stdout
    assert out.strip() == "[]"
