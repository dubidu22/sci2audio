"""The listener's own meanings (#347) through the file and script interfaces."""

from pathlib import Path

import pytest

from sci2audio.app import JobSettings, prepare_script
from sci2audio.app.personal import read_list
from sci2audio.core import BlockKind
from sci2audio.testing import make_document
from sci2audio.textprep import spoken_text
from sci2audio.textprep.personal import Abbreviation


def test_only_the_person_supplies_a_list(tmp_path: Path) -> None:
    path = tmp_path / "abbreviations.toml"
    assert read_list(tmp_path) == ()
    assert not path.exists()
    path.write_text(
        'version = 1\n[[entry]]\nlanguage = "en"\nshort = "ML"\nmeaning = "machine learning"\n'
        '[[entry]]\nlanguage = "de"\nshort = "ML"\nmeaning = "Messleitung"\nsay = "letters"\n',
        encoding="utf-8",
    )
    english, german = read_list(tmp_path)
    assert (english.language, english.short, english.meaning, english.say) == (
        "en",
        "ML",
        "machine learning",
        "voice",
    )
    assert (german.language, german.meaning, german.say) == ("de", "Messleitung", "letters")


@pytest.mark.parametrize(
    "bad",
    [
        'short="ML"\nmeaning="duplicate"',
        'short="x"\nmeaning="bad key"',
        'short="AB"\nmeaning=" "',
        'short="AB"\nmeaning="one\\ntwo"',
        'short="AB"\nmeaning="test"\nsay="guess"',
        'short="AB"\nmeaning="test"\nextra=true',
    ],
)
def test_one_bad_entry_rejects_the_whole_list(tmp_path: Path, bad: str) -> None:
    path = tmp_path / "abbreviations.toml"
    original = (
        'version=1\n[[entry]]\nlanguage="en"\nshort="ML"\nmeaning="machine learning"\n'
        '[[entry]]\nlanguage="en"\n' + bad
    )
    path.write_text(original, encoding="utf-8")
    with pytest.raises(ValueError, match=r"abbreviations.toml.*entry 2"):
        read_list(tmp_path)
    assert path.read_text(encoding="utf-8") == original


@pytest.mark.parametrize(
    ("language", "text", "meaning", "expected"),
    [
        (
            "en",
            "We use ML. We trust ML.",
            "machine learning",
            "We use machine learning. We trust ML.",
        ),
        (
            "de",
            "Die ML gilt. Die ML bleibt.",
            "Messleitung",
            "Die Messleitung gilt. Die ML bleibt.",
        ),
    ],
)
def test_personal_terms_follow_the_hearing_count(
    language: str, text: str, meaning: str, expected: str
) -> None:
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    entries = (
        Abbreviation(language, "ML", meaning),
        Abbreviation("en", "XYZ", "private unused term"),
    )
    result = prepare_script(document, JobSettings(), personal=entries)
    assert spoken_text(result.run.script()) == expected
    assert [entry.short for entry in result.context.personal] == ["ML"]
    [term] = result.glossary().terms
    assert term.long == meaning
    assert term.source == "user"
    assert term.defined_at is None
    assert [use.heard for use in term.uses] == ["full", "short"]


def test_personal_glossary_round_trips_without_an_invented_location() -> None:
    from sci2audio.textprep import glossary_data, glossary_from_data

    document = make_document([(BlockKind.PARAGRAPH, "We use ML.")], "en")
    glossary = prepare_script(
        document, JobSettings(), personal=(Abbreviation("en", "ML", "machine learning"),)
    ).glossary()
    data = glossary_data(glossary)
    assert data["version"] == 2
    assert data["terms"][0]["provenance"] == "list"
    assert data["terms"][0]["defined_at"] is None
    assert glossary_from_data(data) == glossary


@pytest.mark.parametrize(("say", "short"), [("letters", "M.L"), ("word", "Ml"), ("voice", "ML")])
def test_say_as_only_changes_the_short_reading(say: str, short: str) -> None:
    document = make_document([(BlockKind.PARAGRAPH, "Use ML and ML.")], "en")
    result = prepare_script(
        document, JobSettings(), personal=(Abbreviation("en", "ML", "machine learning", say),)
    )
    assert spoken_text(result.run.script()) == f"Use machine learning and {short}."
    [term] = result.glossary().terms
    assert term.say == say
    assert [use.heard for use in term.uses] == ["full", "short"]


def test_script_command_uses_the_local_list_unless_settings_are_ignored(tmp_path: Path) -> None:
    from cli_helpers import Cli

    cli = Cli(tmp_path)
    cli.config.parent.mkdir(exist_ok=True)
    (cli.config.parent / "abbreviations.toml").write_text(
        'version=1\n[[entry]]\nlanguage="en"\nshort="ML"\nmeaning="machine learning"\n',
        encoding="utf-8",
    )
    source = tmp_path / "example.txt"
    source.write_text("We use ML and ML.", encoding="utf-8")
    for folder, flags, expected in (
        ("normal", [], "We use machine learning and ML."),
        ("plain", ["--ignore-settings"], "We use ML and ML."),
    ):
        out = tmp_path / folder
        result = cli("script", source, "-o", out, "--language", "en", *flags)
        assert result.code == 0, result.err
        assert expected in (out / "example.script.txt").read_text(encoding="utf-8")


def test_audio_keeps_only_the_meanings_used_to_make_it(tmp_path: Path) -> None:
    import json

    from test_app_audio_job import FakeVoice, run

    from sci2audio.app.audiobook import audio_record_of

    path = tmp_path / "paper.txt"
    path.write_text("We use ML and ML.", encoding="utf-8")
    ml = Abbreviation("en", "ML", "machine learning")
    job = run(
        path,
        tmp_path,
        FakeVoice(),
        settings=JobSettings(language="en"),
        personal=(ml, Abbreviation("en", "XYZ", "private term")),
    )
    text = job.record.read_text(encoding="utf-8")
    assert "private term" not in text
    assert spoken_text(job.result.run.script()) == "We use machine learning and ML."
    record = audio_record_of(text, json.loads(text)["source"]["sha256"][:16])
    assert record.personal == (ml,)


def test_a_paper_definition_and_a_conflict_both_block_the_global_meaning() -> None:
    for source in (
        "Maximum likelihood (ML) works. We use ML.",
        "Maximum likelihood (ML) and machine learning (ML). We use ML.",
    ):
        document = make_document([(BlockKind.PARAGRAPH, source)], "en")
        normal = prepare_script(document, JobSettings())
        result = prepare_script(
            document, JobSettings(), personal=(Abbreviation("en", "ML", "my list"),)
        )
        assert result.context.personal == ()
        assert result.glossary() == normal.glossary()
        assert result.utterances == normal.utterances


def test_a_meaning_changed_by_another_rule_is_refused_before_speaking() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "Use ML.")], "en")
    with pytest.raises(ValueError, match="ML"):
        prepare_script(document, JobSettings(), personal=(Abbreviation("en", "ML", "length 5 km"),))


def test_a_personal_term_does_not_override_german_grammar_or_the_category_switch() -> None:
    from sci2audio.textprep import Category

    text = "Die ML gilt."
    document = make_document([(BlockKind.PARAGRAPH, text)], "de")
    for settings, long in (
        (JobSettings(), "meine Liste"),
        (JobSettings(switched_off=frozenset({Category.ACRONYMS})), "Messleitung"),
    ):
        result = prepare_script(document, settings, personal=(Abbreviation("de", "ML", long),))
        assert spoken_text(result.run.script()) == text


def test_finishing_a_book_keeps_its_original_list_in_the_script(tmp_path: Path) -> None:
    from cli_helpers import Cli

    cli = Cli(tmp_path)
    cli.config.parent.mkdir()
    path = cli.config.with_name("abbreviations.toml")
    path.write_text(
        'version=1\n[[entry]]\nlanguage="en"\nshort="ML"\nmeaning="machine learning"\n',
        encoding="utf-8",
    )
    source = tmp_path / "example.txt"
    source.write_text("We use ML and ML.", encoding="utf-8")
    out = tmp_path / "out"
    result = cli("convert", source, "-o", out, "--language", "en")
    assert result.code == 0, result.err
    path.write_text("version=1\n", encoding="utf-8")
    again = cli("convert", source, "-o", out, "--with-script", "--keep-settings")
    assert again.code == 0, again.err
    assert "We use machine learning and ML." in (out / "example.script.txt").read_text(
        encoding="utf-8"
    )


def test_a_german_term_kept_short_for_grammar_uses_the_listeners_pronunciation() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "Die ML gilt.")], "de")
    result = prepare_script(
        document, JobSettings(), personal=(Abbreviation("de", "ML", "meine Liste", "letters"),)
    )
    assert spoken_text(result.run.script()) == "Die M.L gilt."
    assert result.glossary().terms[0].uses[0].heard == "short"
