"""The script job writes the paper's glossary beside its records (#346, #1705): `glossary.json`
in the working folder, replaced on every run, read back by `read_glossary`, which refuses a
format or version it does not know."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sci2audio.app import JobError, JobSettings, read_glossary, run_script_job
from sci2audio.app.job import GLOSSARY
from sci2audio.textprep import Category, glossary_data

PAPER = (
    "We train a Multi-Layer Perceptron (MLP). The MLP has two layers.\n\n"
    "The MLP works. The MLP stops.\n"
)


def source(folder: Path, text: str = PAPER) -> Path:
    path = folder / "paper.txt"
    path.write_text(text, encoding="utf-8")
    return path


def heard(work: Path) -> list[str]:
    data = json.loads((work / GLOSSARY).read_text(encoding="utf-8"))
    return [use["heard"] for term in data["terms"] for use in term["uses"]]


def test_the_script_job_writes_the_glossary_in_the_working_folder(tmp_path: Path) -> None:
    out, work = tmp_path / "out", tmp_path / "work"
    done = run_script_job(source(tmp_path), JobSettings(output_folder=out), work)
    assert done.files.glossary == work / "glossary.json"
    data = json.loads((work / "glossary.json").read_text(encoding="utf-8"))
    assert data["format"] == "sci2audio-glossary"
    assert data["version"] == 1
    assert data["language"] == "en"
    [term] = data["terms"]
    assert (term["short"], term["long"], term["source"]) == (
        "MLP",
        "Multi-Layer Perceptron",
        "paper",
    )
    assert heard(work) == ["introduced", "short", "short", "short"]
    # only in the working folder: the output folder holds the script and the report alone
    assert sorted(path.name for path in out.iterdir()) == [
        "paper.report.json",
        "paper.report.md",
        "paper.script.txt",
    ]
    assert sorted(path.name for path in work.iterdir()) == ["glossary.json", "job.json"]


def test_what_was_written_is_read_back(tmp_path: Path) -> None:
    work = tmp_path / "work"
    done = run_script_job(source(tmp_path), JobSettings(), work)
    assert read_glossary(work) == done.result.glossary()
    assert glossary_data(done.result.glossary()) == json.loads(
        (work / GLOSSARY).read_text(encoding="utf-8")
    )


def test_a_rerun_with_other_settings_replaces_it(tmp_path: Path) -> None:
    paper, work = source(tmp_path), tmp_path / "work"
    run_script_job(paper, JobSettings(), work)
    first = heard(work)
    run_script_job(paper, JobSettings(acronym_full_uses=2), work, overwrite=True)
    assert heard(work) != first
    assert heard(work).count("full") == first.count("full") + 1
    off = JobSettings(switched_off=frozenset({Category.ACRONYMS}))
    run_script_job(paper, off, work, overwrite=True)
    assert set(heard(work)) == {"printed"}


def test_a_chapter_not_chosen_is_not_read_in_the_glossary(tmp_path: Path) -> None:
    text = "# One\n\nWe train a Multi-Layer Perceptron (MLP).\n\n# Two\n\nThe MLP works.\n"
    paper = tmp_path / "paper.md"
    paper.write_text(text, encoding="utf-8")
    work = tmp_path / "work"
    done = run_script_job(paper, JobSettings(chapters=(1,)), work)
    chosen = [c.chapter.index for c in done.result.chapters if c.selected]
    data = json.loads((work / GLOSSARY).read_text(encoding="utf-8"))
    uses = data["terms"][0]["uses"]
    assert {use["heard"] for use in uses if use["chapter"] not in chosen} == {"not_read"}
    assert {use["heard"] for use in uses if use["chapter"] in chosen} != {"not_read"}


def test_a_paper_with_no_definition_gets_a_glossary_with_no_terms(tmp_path: Path) -> None:
    work = tmp_path / "work"
    run_script_job(source(tmp_path, "The MLP works.\n"), JobSettings(), work)
    data = json.loads((work / GLOSSARY).read_text(encoding="utf-8"))
    assert data == {"format": "sci2audio-glossary", "version": 1, "language": "en", "terms": []}


def test_no_glossary_yet_reads_as_none(tmp_path: Path) -> None:
    assert read_glossary(tmp_path) is None


def test_an_unknown_version_is_refused_with_a_message_a_person_can_read(tmp_path: Path) -> None:
    work = tmp_path / "work"
    run_script_job(source(tmp_path), JobSettings(), work)
    data = json.loads((work / GLOSSARY).read_text(encoding="utf-8"))
    (work / GLOSSARY).write_text(json.dumps({**data, "version": 7}), encoding="utf-8")
    with pytest.raises(JobError, match=r"glossary\.json.*version 7.*reads version 1"):
        read_glossary(work)
    (work / GLOSSARY).write_text("{not json", encoding="utf-8")
    with pytest.raises(JobError, match=r"glossary\.json.*not a sci2audio glossary"):
        read_glossary(work)
