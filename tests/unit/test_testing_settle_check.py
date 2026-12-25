"""The settle check (#1522, spec #1515): what a second round of the text steps would change,
each step reading its blocks with the edits the other steps accepted."""

from __future__ import annotations

import importlib.util
import sys
from collections import Counter
from pathlib import Path

import pytest

from sci2audio.core import Block, BlockKind, Span
from sci2audio.testing import SettleReport, make_document, settle_check
from sci2audio.textprep import BUILT_IN_STEPS, StepContext, run_steps

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "tests" / "corpus"
EN = StepContext("en")

# Every block keeps steps busy side by side, each reading the same with or without what the
# others did: a link and a citation removed, units, an abbreviation and a number spelled out.
AGREEING = make_document(
    [
        (BlockKind.HEADING, "Results"),
        (BlockKind.PARAGRAPH, "The rod is 3 m long and weighs 5 kg (Smith, 2019)."),
        (BlockKind.PARAGRAPH, "See https://example.org for the data, e.g. the tables."),
    ]
)

# #2626, open: the numbers step leaves the "2.50" glued to "ca." as printed, but after the words
# the abbreviations step reads there ("circa 2.50") it reads its digits, as a second run does
DECIMAL_AFTER_ABBREVIATION = make_document(
    [
        (BlockKind.PARAGRAPH, "The first block stays as printed."),
        (BlockKind.PARAGRAPH, "See ca.2.50 here."),
    ]
)


def test_a_document_whose_views_already_agree_reports_nothing() -> None:
    report = settle_check(AGREEING, EN)

    assert report.disagreements == ()
    assert report.changed_blocks == frozenset()
    # not empty because nothing was looked at: several steps edited these blocks
    edited = {outcome.edit.step for outcome in run_steps(AGREEING, EN).outcomes}
    assert {"units", "citations", "links", "abbreviations"} <= edited
    assert report.blocks == 3


def test_a_known_second_run_issue_is_reported_with_its_block_span_and_two_steps() -> None:
    report = settle_check(DECIMAL_AFTER_ABBREVIATION, EN)

    (found,) = report.disagreements
    assert found.block == 1
    assert found.step == "numbers"
    assert found.others == ("abbreviations",)
    # the numbers step would read the decimal after the abbreviation the other step reads
    assert found.span == Span(1, 7, 11)
    assert DECIMAL_AFTER_ABBREVIATION.text_of(found.span) == "2.50"
    assert (found.was, found.would_be) == ("2.50", "2 point 5 0")
    assert report.changed_blocks == frozenset({1})
    assert report.pairs() == {("numbers", "abbreviations"): 1}


def test_the_other_step_is_named_where_its_edit_stands_in_another_block() -> None:
    """The links step leaves out a note that is only a link; read without it, the footnotes
    step finds no note for the mark "4" and would leave the mark in."""
    document = make_document(
        [
            (BlockKind.PARAGRAPH, "The service is described online.4 It works."),
            Block(BlockKind.FOOTNOTE, "4 https://example.org/service", label="4"),
        ],
        tags={0: [(32, 33, "sup")]},
    )

    (found,) = settle_check(document, EN).disagreements

    assert (found.step, found.others, found.span) == ("footnotes", ("links",), Span(0, 32, 33))
    assert (found.was, found.would_be) == ("", "4")


def test_the_check_times_both_rounds() -> None:
    report = settle_check(DECIMAL_AFTER_ABBREVIATION, EN)

    assert report.first_round > 0
    assert report.extra_round > 0


def test_the_check_changes_neither_the_document_nor_the_first_round() -> None:
    before = run_steps(DECIMAL_AFTER_ABBREVIATION, EN)

    settle_check(DECIMAL_AFTER_ABBREVIATION, EN)

    assert run_steps(DECIMAL_AFTER_ABBREVIATION, EN) == before


def test_a_step_of_a_switched_off_category_is_not_checked() -> None:
    off = {step.category for step in BUILT_IN_STEPS if step.id == "abbreviations"}

    report = settle_check(DECIMAL_AFTER_ABBREVIATION, EN, switched_off=off)

    assert report.disagreements == ()


def load_script():
    name = "sci2audio_settle_check_script"
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "settle_check.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_the_script_prints_the_report_for_a_text(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    script = load_script()
    monkeypatch.setattr(sys, "argv", ["settle_check.py", "en", "See ca.2.50 here."])

    assert script.main() == 1

    printed = capsys.readouterr().out
    assert "abbreviations" in printed
    assert "numbers" in printed
    assert "'2.50' -> '2 point 5 0'" in printed


def test_the_script_says_so_when_a_text_settles(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    script = load_script()
    monkeypatch.setattr(sys, "argv", ["settle_check.py", "en", "It is 3 m long."])

    assert script.main() == 0

    assert "SETTLED" in capsys.readouterr().out


# ---- the corpus (nightly) ----------------------------------------------------------------


def corpus_samples() -> list[Path]:
    """Every sample document of the corpus, as the corpus comparison runs them."""
    found = sorted((CORPUS / "papers").glob("*.pdf"))
    for pattern in ("epub/*.epub", "markdown/*.md", "text/*.txt"):
        found += sorted(CORPUS.glob(pattern))
    return found


def corpus_report(reports: dict[str, SettleReport]) -> list[str]:
    """The totals for the owner (#1515: whether the runner should build views in rounds):
    blocks a second round would change, the pairs of steps that disagree and how often, the
    time of both rounds, and every disagreement."""
    blocks = sum(report.blocks for report in reports.values())
    changed = sum(len(report.changed_blocks) for report in reports.values())
    found = sum(len(report.disagreements) for report in reports.values())
    first = sum(report.first_round for report in reports.values())
    extra = sum(report.extra_round for report in reports.values())
    pairs: Counter[tuple[str, str]] = Counter()
    for report in reports.values():
        pairs.update(report.pairs())
    lines = [
        f"samples: {len(reports)}",
        f"blocks a second round would change: {changed} of {blocks}",
        f"disagreements: {found}",
        f"first round: {first:.2f} s, extra round: {extra:.2f} s ({extra / first:.2f}x)",
        "pairs (step that would read differently / other step involved, count):",
        *(f"  {count:5d}  {step} / {other or '-'}" for (step, other), count in pairs.most_common()),
        "per sample (changed blocks of blocks, first round s, extra round s):",
    ]
    for name, report in reports.items():
        lines.append(
            f"  {name}: {len(report.changed_blocks)} of {report.blocks}, "
            f"{report.first_round:.2f} s, {report.extra_round:.2f} s"
        )
    lines.append("disagreements (sample, block, span, step / others, was -> would be):")
    for name, report in reports.items():
        for each in report.disagreements:
            span = each.span
            lines.append(
                f"  {name} {span.block} {span.start}-{span.end} {each.step} / "
                f"{', '.join(each.others) or '-'}: {each.was!r} -> {each.would_be!r}"
            )
    return lines


@pytest.mark.benchmark
def test_benchmark_the_settle_check_on_the_corpus(benchmark) -> None:  # type: ignore[no-untyped-def]
    from sci2audio.app import JobSettings
    from sci2audio.app.job import read_document

    settings = JobSettings()
    documents = {
        path.name: read_document(path, settings, lambda _phase: None) for path in corpus_samples()
    }
    reports: dict[str, SettleReport] = {}

    def check() -> None:
        for name, document in documents.items():
            context = StepContext(document.language)
            reports[name] = settle_check(document, context, switched_off=settings.switched_off)

    benchmark.pedantic(check, rounds=1, iterations=1)
    print("\n".join(corpus_report(reports)))
    benchmark.extra_info["blocks"] = sum(report.blocks for report in reports.values())
    benchmark.extra_info["changed blocks"] = sum(
        len(report.changed_blocks) for report in reports.values()
    )
    benchmark.extra_info["first round s"] = sum(r.first_round for r in reports.values())
    benchmark.extra_info["extra round s"] = sum(r.extra_round for r in reports.values())
    # 14 papers (Jones since #1697, regMMD since #1698, Qiu since #1699, the eLife paper since
    # #1871), 1 EPUB, 2 Markdown and 2 text samples
    assert len(reports) == 19
    assert all(report.problems == () for report in reports.values())
