"""The script job on the corpus papers (#70): golden files of the script and the report for
two papers, and every paper's chapters.

The golden files change with every text step that lands (#64 to #68): accept a wanted
change with `uv run pytest --snapshot-update` and explain the diff in the PR.
"""

import json
from collections.abc import Sequence
from functools import cache
from pathlib import Path

import pytest
from syrupy.assertion import SnapshotAssertion

from sci2audio.app import JobSettings, ScriptJob, run_script_job
from sci2audio.core import ScriptPiece
from sci2audio.textprep import TermUse, UseHeard

pytestmark = pytest.mark.timeout(120)

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
PAPERS = sorted((CORPUS / "papers").glob("*.pdf"))
# The German paper's script and report are recorded as main reads it: they change with every
# German text rule that lands (#130, #101, #212), which records them again (#235, D-510).
GOLDEN = ["acl2023-hardt-ellipsis", "arxiv2017-maass-privacyscore", "joss2021-waskom-seaborn"]
# Steps that do not speak German yet, with the Issue that teaches them (#235, D-509): on the
# German paper they are reported as not run. An Issue that lands takes its steps out.
# #101, #130 and #212 taught every step German, and #1702 the acronyms step
GERMAN_LATER_STEPS: dict[str, int] = {}
GERMAN = {"arxiv2017-maass-privacyscore", "zfpp2026-bartmann-klimaethik"}

# Chapter titles per paper as laid out today; "*" marks the reference list (not chosen).
CHAPTERS = {
    "acl2023-chi-plue": [
        "PLUE: Language Understanding Evaluation Benchmark for Privacy Policies in "
        "English", "Abstract", "1 Introduction",
        "2 Policy Language Understanding Evaluation (PLUE) Benchmark", "3 Experiment Results",
        "4 Related Work", "5 Conclusion and Future work", "Limitations", "Ethics Statement",
        "Acknowledgements", "*References", "Supplementary Material: Appendices",
        "ACL 2023 Responsible NLP Checklist",
    ],
    "acl2023-hardt-ellipsis": [
        "Ellipsis-Dependent Reasoning: a New Challenge for Large Language Models",
        "Abstract", "1 Introduction", "2 Related Work", "3 Data",
        "4 Test", "5 Results", "6 Analysis", "7 Conclusion", "8 Limitations", "*References",
        "A Appendix", "ACL 2023 Responsible NLP Checklist",
    ],
    "acl2023-nowak-prefix-probabilities": [
        "A Fast Algorithm for Computing Prefix Probabilities",
        "Abstract", "1 Introduction", "2 Preliminaries",
        "3 Jelinek and Lafferty (1991)", "4 Our Speed-up", "5 Generalization to Semirings",
        "6 Conclusion", "Limitations", "Ethics Statement", "Acknowledgements", "*References",
        "A Proof of Lem. 1", "B Extension of Alg. 3 to Semirings",
    ],
    "arxiv2024-arsiwalla-qualia-meaning": [
        "Qualia and the Formal Structure of Meaning", "Abstract", "1 Introduction",
        "2 Subjective Meaning in Phenomenology of Experience",
        "3 Do Raw Feels Have Subjective Meaning?", "4 The Formal Structure of Meaning",
        "5 Discussion", "Acknowledgments", "*References",
    ],
    # IEEE sections, found by number and place (#1763)
    "arxiv2021-jones-scaling-laws": [
        "Scaling Scaling Laws with Board Games",
        "I. INTRODUCTION", "II. BACKGROUND", "III. METHODS",
        "IV. RESULTS", "V. DISCUSSION", "ACKNOWLEDGEMENTS", "*REFERENCES", "APPENDIX",
    ],
    "arxiv2017-maass-privacyscore": [
        "PrivacyScore", "1 Einleitung", "2 Verwandte Arbeiten", "3 PrivacyScore im Überblick",
        "4 Sicherheits- und Privatheitstests", "5 Ethische Fragestellungen",
        "6 Rechtliche Fragestellungen", "7 Schlussbemerkungen", "*Literaturverzeichnis",
    ],
    "arxiv2024-liu-orbital-hall": [
        "Dominance of extrinsic scattering mechanisms in the orbital Hall effect: "
        "graphene, transition metal dichalcogenides and topological antiferromagnets"
    ],
    # the title from the file's metadata, for the front matter (#1699)
    "arxiv2026-qiu-bilevel": [
        "Lower-Level Agnostic Bilevel Optimization", "Abstract", "1 Introduction",
        "2 Related Work", "3 The LeGo-BiO Algorithm", "4 Theoretical Performance Analysis",
        "5 Numerical Experiments", "6 Conclusion", "Acknowledgements", "*References",
        "A Experimental Details and Additional Results", "B Discussion", "C Supporting Lemmas",
        "D Theoretical Analysis for LeGo-BiO in Deterministic Setting",
        "E Theoretical Analysis for LeGo-BiO in Stochastic Setting", "F Broader Impacts",
    ],
    # the title from the file's metadata, for the front matter (#1698)
    "computo2025-alquier-regmmd": [
        "regMMD: an R package for parametric estimation and regression with maximum mean "
        "discrepancy",
        "Abstract", "1 Introduction", "2 Statistical background",
        "3 Package content and implementation", "4 Detailed examples", "5 Conclusion",
        "*References", "Session information",
    ],
    # the file's metadata has no title, so the front matter takes page 1's (#2849)
    "elife2026-fine-theory": [
        "The power of theory in the life sciences",
        "What is a theory?", "Darwin, the theoretical biologist",
        "Schrödinger and the information age of biology",
        "Theory in the age of cell-resolved computational biology",
        "Changes to the practice of biology", "Acknowledgements", "*References",
    ],
    "joss2021-waskom-seaborn": [
        "seaborn: statistical data visualization", "Summary", "Statement of need", "Example",
        "Overview", "Acknowledgements", "*References",
    ],
    # German, with page 1's title for the front matter (#468, #2849)
    "zfpp2026-bartmann-klimaethik": [
        "Wie die Klimaethik ihren Gegenstand neu denkt: Zur Konzeptualisierung des Klimawandels",
        "1 Einleitung",
        "2 Der Klimawandel – ein „Hyperobjekt“?",  # noqa: RUF001
        "3 Ethik des Klimawandels – Das distributive Paradigma",  # noqa: RUF001
        "4 Klimaverantwortung und strukturelle Ungerechtigkeit",
        "5 Nonanthropozentrismus und Biodiversität", "6 Fazit", "*Literatur",
    ],
    "joss2022-biggs-pymedphys": [
        "PyMedPhys: A community effort to develop an open, Python-based standard library for "
        "medical physics applications", "Summary", "Statement of need", "Acknowledgements",
        "*References",
    ],
    # its sections at body size, found by number and place since #1763
    "sci2audio-ieee-sample": [
        "Hearing the Outline: Numbered Headings in Spoken Papers", "I. Introduction",
        "II. Background", "III. Method", "IV. Results", "V. Discussion", "VI. Conclusion",
        "Acknowledgment", "*References",
    ],
    "sci2audio-sample-superscript-citations": [
        "Quiet Nights: Traffic Noise and Sleep in Cities and in the Laboratory", "Abstract",
        "1 Introduction", "2 Surveys at Home", "3 Recordings in the Bedroom",
        "4 Experiments in the Laboratory", "5 Discussion", "*References",
    ],
}  # fmt: skip


@cache
def job(stem: str, folder: Path) -> ScriptJob:
    return run_script_job(
        CORPUS / "papers" / f"{stem}.pdf", JobSettings(output_folder=folder), folder / "work"
    )


@pytest.fixture(scope="module")
def out(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("corpus-jobs")


def test_every_paper_is_listed() -> None:
    assert sorted(CHAPTERS) == [paper.stem for paper in PAPERS]


@pytest.mark.parametrize("stem", sorted(CHAPTERS))
def test_every_paper_runs_with_its_chapters_and_no_problem(stem: str, out: Path) -> None:
    done = job(stem, out)
    got = [("" if c.selected else "*") + c.chapter.title for c in done.result.chapters]
    assert got == CHAPTERS[stem]
    assert done.report.problems == ()
    if stem in GERMAN:
        assert set(done.report.not_run) == set(GERMAN_LATER_STEPS)
    else:
        assert done.report.not_run == ()
    assert all(c.spoken > 0 for c in done.result.chapters if c.selected)


@pytest.mark.parametrize("stem", GOLDEN)
def test_the_script_is_as_recorded(stem: str, out: Path, snapshot: SnapshotAssertion) -> None:
    assert job(stem, out).files.script.read_text(encoding="utf-8") == snapshot


@pytest.mark.parametrize("stem", GOLDEN)
def test_the_report_is_as_recorded(stem: str, out: Path, snapshot: SnapshotAssertion) -> None:
    done = job(stem, out)
    data = json.loads(done.files.report_json.read_text(encoding="utf-8"))
    data["sci2audio"] = "<version>"  # changes with every release, not with the job
    assert data == snapshot(name="json")
    assert done.files.report_markdown.read_text(encoding="utf-8") == snapshot(name="markdown")


# the paper's glossary (#1705): two terms, one said in full and one only introduced
GLOSSARY_PAPER = "acl2023-hardt-ellipsis"


def test_the_glossary_is_as_recorded(tmp_path: Path, snapshot: SnapshotAssertion) -> None:
    # a working folder of its own: the cached jobs share one, and each replaces the glossary
    work = tmp_path / "work"
    source = CORPUS / "papers" / f"{GLOSSARY_PAPER}.pdf"
    done = run_script_job(source, JobSettings(output_folder=tmp_path), work)
    assert done.files.glossary == work / "glossary.json"
    assert json.loads(done.files.glossary.read_text(encoding="utf-8")) == snapshot(name="json")


@pytest.mark.parametrize("stem", sorted(CHAPTERS))
def test_every_paper_s_glossary_agrees_with_its_script(stem: str, out: Path) -> None:
    done = job(stem, out)
    run = done.result.run
    chosen = {c.chapter.index for c in done.result.chapters if c.selected}
    for term in done.result.glossary().terms:
        longs = [form.lower() for form in (term.long, term.plural) if form]
        for use in term.uses:
            said = said_over(run.script(), run.document.blocks[use.block].text, use).lower()
            if use.heard is UseHeard.FULL:
                assert any(long in said for long in longs), (stem, use, said)
            elif use.heard is UseHeard.SHORT:
                assert not any(long in said for long in longs), (stem, use, said)
            elif use.heard is UseHeard.NOT_READ:
                assert use.chapter not in chosen or use.form.lower() not in said, (stem, use)
            else:  # the bridge stands around the short form
                assert use.heard is UseHeard.INTRODUCED
                around = said_over(run.script(), run.document.blocks[use.block].text, use, 1)
                assert ", abbreviated as" in around or "short for" in around or "kurz" in around


def said_over(script: Sequence[ScriptPiece], printed: str, use: TermUse, wider: int = 0) -> str:
    """What the script says over a use's characters, `wider` more on each side."""
    start, end = use.start - wider, use.end + wider
    out = []
    for piece in script:
        span = piece.span
        if span.block != use.block or not (span.start < end and start < span.end):
            continue
        if piece.text == printed[span.start : span.end]:
            out.append(printed[max(span.start, start) : min(span.end, end)])
        else:
            out.append(piece.text)
    return "".join(out)


@pytest.mark.benchmark
def test_benchmark_script_job(tmp_path: Path, benchmark) -> None:  # type: ignore[no-untyped-def]
    """A 20-page paper is prepared in under 30 s (#11): the 28-page arsiwalla paper."""
    source = CORPUS / "papers" / "arxiv2024-arsiwalla-qualia-meaning.pdf"

    def run() -> ScriptJob:
        return run_script_job(
            source, JobSettings(output_folder=tmp_path), tmp_path / "work", overwrite=True
        )

    benchmark.pedantic(run, rounds=3, iterations=1)
    assert benchmark.stats.stats.max < 30
