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
from test_layout_graphics import plot_pages

from sci2audio.core import Content
from sci2audio.layout import build_document
from sci2audio.layout import figure_text as figure_module
from sci2audio.layout import graphics as graphics_module
from sci2audio.layout import order as order_module
from sci2audio.testing import LabelAnswer, LabelReport, describe_labels, label_check
from sci2audio.testing.labels import (
    CAPTIONED,
    COLUMN_TOP,
    GRAPHICS,
    GUTTER,
    ORDER,
    PairCount,
    Reading,
)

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
    for row in labels:  # each rule that must be asked was asked, and takes the row
        assert dict(row.answers) == dict.fromkeys((ORDER, GUTTER, CAPTIONED), LabelAnswer.LABEL)
        assert row.read is Reading.FIGURE


def test_the_932_page_reports_each_label_row_with_both_answers() -> None:
    report = label_check(column_top_chart())

    assert [(row.page, row.text) for row in report.disagreements] == [
        (1, "lab0 lab2"),
        (1, "lab1 lab3"),
    ]
    for row in report.disagreements:
        assert row.answers[COLUMN_TOP] is LabelAnswer.LABEL
        assert row.answers[GRAPHICS] is LabelAnswer.TEXT
        assert row.read is Reading.TEXT  # column-top labels are blocks of their own
    assert report.pairs()[(COLUMN_TOP, GRAPHICS)] == PairCount(2, 2, 0)
    assert (report.figures, report.in_captioned, report.in_uncaptioned, report.in_none) == (
        1,
        0,
        1,
        0,
    )
    assert report.named == 0


def test_the_report_names_document_page_row_and_each_rule_s_answer() -> None:
    printed = "\n".join(describe_labels({"932.pdf": label_check(column_top_chart())}))

    assert "column top / graphics: 2 of 2" in printed
    assert "932.pdf p. 1: column top / graphics 2 of 2" in printed
    assert (
        "932.pdf p. 1 'lab0 lab2': column top: a label, graphics: not a label; read as text"
        in printed
    )
    assert "1 in figures no caption names" in printed


def test_the_check_changes_neither_the_document_nor_the_rules() -> None:
    """The rules are watched for one build only: the build gives the same document as
    without the check, and each rule is the program's own again after it."""
    page = column_top_chart()
    kept = (order_module._figure_labels, graphics_module._labels, figure_module._Finder)

    before = build_document(page)
    label_check(page)

    assert (order_module._figure_labels, graphics_module._labels, figure_module._Finder) == kept
    assert build_document(page) == before


@pytest.mark.parametrize(
    ("end", "answer", "read"),
    [("on", LabelAnswer.TEXT, Reading.TEXT), ("abbreviation", LabelAnswer.LABEL, Reading.FIGURE)],
)
def test_the_gutter_rule_answers_as_the_paragraph_builder_settles_its_runs(
    end: str, answer: LabelAnswer, read: Reading
) -> None:
    """#958: ticks on a gutter drawing after a left column that ends no sentence are a
    contingent run, the figure's only where the paragraph builder settles it so
    (`test_layout_figure_blocks`, "gutter-ticks-on-it"): the column running on, it does not
    and they stay running text; ending in an abbreviation, it does and they are read into
    the figure's block. Unsettled, both would answer "not a label"."""
    report = label_check(PAGES["gutter-ticks-on-it"](ENDS[end]))

    (ticks,) = [row for row in report.rows if row.text == "x 10 time"]
    assert ticks.answers[GUTTER] is answer
    assert ticks.read is read


def test_the_graphics_rule_answers_by_its_own_criteria() -> None:
    """The #895 labels on an uncaptioned gutter drawing are set in the body size: the
    figure text reads them into the figure's block (#932), which the graphics pass then
    holds, but its own rule (#55, lines smaller than the body text) takes none of them."""
    report = label_check(PAGES["gutter-labels"](ENDS["stop"]))

    labels = [row for row in report.rows if row.text.startswith("lab")]
    assert len(labels) == 2
    for row in labels:
        assert row.answers[GRAPHICS] is LabelAnswer.TEXT
        assert row.answers[GUTTER] is LabelAnswer.LABEL
        assert row.read is Reading.FIGURE


def test_a_figure_the_gutter_rule_declines_is_told_from_a_judgement_on_its_rows() -> None:
    """The #895 labels with a row far under them that opens no caption: the gutter rule
    finds no labels and caption and declines the figure, and the column-top rule takes the
    labels (`test_layout_figure_text`). The pair is counted as a disagreement, and as one
    where the gutter rule declined."""
    report = label_check(PAGES["gutter-labels-row-far-under"](ENDS["stop"]))

    labels = [row for row in report.rows if row.text.startswith("lab")]
    assert len(labels) == 2
    for row in labels:
        assert row.answers[GUTTER] is LabelAnswer.DECLINED
        assert row.answers[COLUMN_TOP] is LabelAnswer.LABEL
        assert row.disagrees
        assert not row.only_declined  # the graphics rule does not take them either
    assert report.pairs()[(GUTTER, COLUMN_TOP)] == PairCount(3, 2, 2)


@pytest.mark.parametrize(
    "name", ["found", "_figure_rows", "_column_tops", "_label", "_figure_labels", "_labels"]
)
def test_a_rule_the_check_no_longer_sees_fails_it(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = {"_figure_labels": order_module, "_labels": graphics_module}.get(
        name, figure_module._Finder
    )
    monkeypatch.delattr(owner, name)

    with pytest.raises(AttributeError, match=name):
        label_check(column_top_chart())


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
    """Qiu's page 9, since maass's page 3 has the two rules agree (#1941)."""
    script = load_script()
    paper = PAPERS / "arxiv2026-qiu-bilevel.pdf"
    monkeypatch.setattr(sys, "argv", ["label_check.py", str(paper)])

    assert script.main() == 1

    printed = capsys.readouterr().out
    assert "documents: 1\n" in printed
    assert "arxiv2026-qiu-bilevel.pdf p. 9 'Training Loss': column top: not a label" in printed


def test_the_column_top_rule_takes_a_figure_s_own_text_around_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """#1941: maass's page 3 sets the text of its column-top figure in a font of its own, its
    first rows beside the drawing, not on it, so the column-top rule took none of them where
    the caption's figure holds them all. As a plot's own text (`geometry.plot_text`) the
    column-top rule takes them too, and the two agree on every row."""
    script = load_script()
    paper = PAPERS / "arxiv2017-maass-privacyscore.pdf"
    monkeypatch.setattr(sys, "argv", ["label_check.py", str(paper)])

    assert script.main() == 0

    printed = capsys.readouterr().out
    assert "arxiv2017-maass-privacyscore.pdf p. 3: column top / captioned 0 of 11" in printed
    assert "disagreements (0;" in printed


def test_a_plot_at_a_page_top_has_its_own_text_taken_by_both_rules() -> None:
    """#1941, regMMD's page 12: a plot opening its column, its tick labels and axis title in
    a font of its own left of it. The column-top rule and the graphics rule both take every
    row of it, and the document reads them in the figure's block."""
    report = label_check(plot_pages())

    assert report.disagreements == ()
    own = [row for row in report.rows if row.page == 2 and not row.text.startswith("Running")]
    assert len(own) == 5  # the y ticks (one in a row with the axis title), the x ticks, "x"
    asked = [row for row in own if COLUMN_TOP in row.answers]
    assert asked
    for row in own:
        assert set(row.answers.values()) == {LabelAnswer.LABEL}, row
        assert row.read is Reading.FIGURE


def test_the_script_reads_the_paper_kept_for_its_column_top_figures(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """#1600: Jones puts the column-top rule and the caption rule to the same rows on five
    pages, where the eight papers of `papers/` that came before it do so on four, and the two
    agree on every row. Kept in `label-check/` for this until layout read it (#1697)."""
    script = load_script()
    paper = PAPERS / "arxiv2021-jones-scaling-laws.pdf"
    monkeypatch.setattr(sys, "argv", ["label_check.py", str(paper)])

    assert script.main() == 0

    printed = capsys.readouterr().out
    assert "documents: 1\n" in printed
    assert "arxiv2021-jones-scaling-laws.pdf p. 4: column top / captioned 0 of 24" in printed
    assert "disagreements (0;" in printed


# ---- the totals for the owner (#1547) -------------------------------------------------------


def test_report_the_label_rules_on_the_corpus() -> None:
    """Every paper of the corpus, read as the app reads it (the other samples are read from
    their tags and have no figure on a page): the totals, printed for the issue."""
    from sci2audio.extraction import extract_pdf

    reports: dict[str, LabelReport] = {
        path.name: label_check(extract_pdf(path)) for path in sorted(PAPERS.glob("*.pdf"))
    }

    print("\n".join(["corpus papers:", *describe_labels(reports)]))
    # the IEEE sample (#799) and the superscript-citation sample (#1505) have no figure;
    # regMMD's uncaptioned plots since #1698, Qiu's wrapped figure since #1699
    assert len(reports) == 13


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
