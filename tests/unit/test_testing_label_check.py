"""The label check (#1547): on which rows the rules that decide what a figure's label is
disagree. A measurement, so none of it runs in the fast suite (the issue's acceptance
criteria): every test here is `slow` and runs nightly.

The pages are those of `test_layout` as `test_layout_figure_blocks` draws them."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
from test_layout import bar_chart, chart_labels, content, gutter_labels, gutter_page, line
from test_layout_figure_blocks import ENDS, PAGES

from sci2audio.core import Content
from sci2audio.layout import build_document
from sci2audio.layout import figure_text as figure_module
from sci2audio.layout import graphics as graphics_module
from sci2audio.layout import order as order_module
from sci2audio.testing import LabelAnswer, LabelReport, describe_labels, label_check
from sci2audio.testing.labels import COLUMN_TOP, GRAPHICS, GUTTER

pytestmark = pytest.mark.slow

ROOT = Path(__file__).resolve().parents[2]
PAPERS = ROOT / "tests" / "corpus" / "papers"


def agreeing() -> Content:
    """The #895 page with the labels on the drawing in the gutter and the caption under
    them, the left column ending a sentence (#932, #933): the reading order's rule, the
    gutter's and the captioned figure's all take the labels and leave the caption."""
    labels = gutter_labels()
    return gutter_page("L29.", [*labels, line("Figure 1: a thing", 240, 280, 356)])[0]


def column_top_chart() -> Content:
    """The #932 page: a bar chart at the right column's top with two rows of labels on it set
    in the body size. #932 made them the figure's (`column top`), where the graphics pass's
    rule for a figure no caption names (#55) takes only lines set smaller than the body
    text, which these are not."""
    left = [line("L29" if k == 29 else f"L{k}", 70, 80 + 14 * k, 290) for k in range(30)]
    right = [line(f"R{k}", 306, 214 + 14 * k, 526) for k in range(20)]
    return content(left + right + chart_labels(310), drawings=bar_chart(310))


def test_a_page_where_the_rules_agree_reports_nothing() -> None:
    report = label_check(agreeing())

    assert report.disagreements == ()
    labels = [row for row in report.rows if row.text.startswith("lab")]
    assert len(labels) == 2
    assert all(len(row.answers) >= 2 for row in labels)  # asked, not merely left out
    assert {a for row in labels for a in row.answers.values()} == {LabelAnswer.LABEL}


def test_the_932_page_reports_each_label_row_with_both_answers() -> None:
    report = label_check(column_top_chart())

    assert [(row.page, row.text) for row in report.disagreements] == [
        (1, "lab0 lab2"),
        (1, "lab1 lab3"),
    ]
    for row in report.disagreements:
        assert row.answers[COLUMN_TOP] is LabelAnswer.LABEL
        assert row.answers[GRAPHICS] is LabelAnswer.TEXT
    assert report.pairs()[(COLUMN_TOP, GRAPHICS)] == (2, 2)
    assert report.figures == 1
    assert report.captioned == 0


def test_the_report_names_document_page_row_and_each_rule_s_answer() -> None:
    printed = "\n".join(describe_labels({"932.pdf": label_check(column_top_chart())}))

    assert "column top / graphics: 2 of 2" in printed
    assert "932.pdf p. 1: column top / graphics 2 of 2" in printed
    assert "932.pdf p. 1 'lab0 lab2': column top: a label, graphics: not a label" in printed


def test_the_check_changes_neither_the_document_nor_the_rules() -> None:
    """The rules are watched for one build only: the build gives the same document as
    without the check, and each rule is the program's own again after it."""
    page = column_top_chart()
    kept = (order_module._figure_labels, graphics_module._labels, figure_module._Finder)

    before = build_document(page)
    label_check(page)

    assert (order_module._figure_labels, graphics_module._labels, figure_module._Finder) == kept
    assert build_document(page) == before


def test_the_gutter_rule_answers_as_the_paragraph_builder_settles_its_runs() -> None:
    """#958: the #895 labels after a left column that runs on are the figure's only where
    the paragraph builder settles their run so; with ticks on the drawing and the column
    running on, it does not, and the ticks stay running text (`test_layout_figure_blocks`,
    "gutter-ticks-on-it")."""
    report = label_check(PAGES["gutter-ticks-on-it"](ENDS["on"]))

    (ticks,) = [row for row in report.rows if row.text == "x 10 time"]
    assert ticks.answers[GUTTER] is LabelAnswer.TEXT


def load_script():
    name = "sci2audio_label_check_script"
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "label_check.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_the_script_prints_the_report_for_a_document(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    script = load_script()
    paper = PAPERS / "arxiv2017-maass-privacyscore.pdf"
    monkeypatch.setattr(sys, "argv", ["label_check.py", str(paper)])

    assert script.main() == 1

    printed = capsys.readouterr().out
    assert "documents: 1;" in printed
    assert "arxiv2017-maass-privacyscore.pdf p. 3 'Besucher': column top: not a label" in printed


# ---- the totals for the owner (#1547) -------------------------------------------------------


def test_report_the_label_rules_on_the_corpus() -> None:
    """Every paper of the corpus, read as the app reads it (the other samples are read from
    their tags and have no figure on a page): the totals, printed for the issue."""
    from sci2audio.extraction import extract_pdf

    reports: dict[str, LabelReport] = {
        path.name: label_check(extract_pdf(path)) for path in sorted(PAPERS.glob("*.pdf"))
    }

    print("\n".join(["corpus papers:", *describe_labels(reports)]))
    assert len(reports) == 8


def test_report_the_label_rules_on_the_generated_figure_pages() -> None:
    """The made-up pages of the figure tests (`test_layout_figure_blocks.PAGES`, each with
    every end of its left column, `ENDS`): generated pages, not real ones, which reach every
    branch of the figure text the corpus hardly reaches."""
    reports = {
        f"{name}/{end}": label_check(page(text))
        for name, page in PAGES.items()
        for end, text in ENDS.items()
    }

    print("\n".join(["generated figure pages (not real pages):", *describe_labels(reports)]))
    assert len(reports) == len(PAGES) * len(ENDS)
