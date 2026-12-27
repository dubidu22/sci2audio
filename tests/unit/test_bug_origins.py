"""The count of what introduced each fixed bug (`scripts/bug_origins.py`, #1497)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).parents[2] / "scripts" / "bug_origins.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("bug_origins", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["bug_origins"] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("body", "origins"),
    [
        ("Closes #5\n\nIntroduced by: #12\n", {12}),
        ("Introduced by: #12, #13", {12, 13}),
        ("Introduced by: #12\nIntroduced by: #13 (the second half)", {12, 13}),
        # what stands in brackets says which bug, not which PR caused it
        ("Introduced by: #2712 (#2726 and #2733)\nIntroduced by: none (#2732)", {2712}),
        ("Introduced by: none", set()),
        ("Introduced by: none, the rule was never right", set()),
        ("**Introduced by:** #12\r\n", {12}),
        ("It was introduced by: #12, see there", None),
        ("Introduced by: a merge", None),
        ("", None),
    ],
)
def test_the_line_names_the_prs(script: ModuleType, body: str, origins: set[int] | None) -> None:
    assert script.origins_of(body) == origins


def test_the_closed_issues_are_read_from_the_body(script: ModuleType) -> None:
    body = "Closes #5\nfixes #6, and see #7\nCloses https://github.com/dubidu22/sci2audio/issues/8"
    assert script.closed_by(body) == {5, 6, 8}


def test_the_report_counts_regressions_causes_and_missing_lines(script: ModuleType) -> None:
    def pr(number: int, title: str, body: str) -> dict[str, object]:
        return {"number": number, "title": title, "body": body}

    merged = [
        pr(10, "web: a new page (#1)", "Closes #1"),
        pr(11, "textprep: a rule (#2)", "Closes #2\nIntroduced by: none"),
        pr(12, "web: the page scrolls (#3)", "Closes #3\nIntroduced by: #10"),
        pr(13, "web: the page is read (#4)", "Closes #4\nIntroduced by: #10"),
        pr(14, "layout: a column (#5)", "Closes #5"),
    ]
    report = script.report(merged, bugs={2, 3, 4, 5})
    assert report == [
        "5 merged PRs, 4 of them fixes; 3 carry the line.",
        "Regressions: 2 of 3 fixes (67 %); never right: 1.",
        "PRs that caused a bug: 1 of 5 merged (20 %).",
        "",
        "Regressions by area:",
        "  web        2 of 2 fixes",
        "  textprep   0 of 1 fix",
        "",
        "PRs named most:",
        "  #10  2  web: a new page (#1)",
        "",
        "Fixes without the line (1):",
        "  #14  layout: a column (#5)",
    ]


def test_a_cause_from_before_the_period_is_told_apart(script: ModuleType) -> None:
    merged = [{"number": 12, "title": "web: x (#3)", "body": "Closes #3\nIntroduced by: #10"}]
    lines = script.report(merged, bugs={3})
    assert "PRs that caused a bug: 0 of 1 merged (0 %); 1 more is older." in lines
    assert "  #10  1  (merged before the period)" in lines


def test_a_long_list_of_missing_lines_is_cut(script: ModuleType) -> None:
    merged = [
        {"number": n, "title": f"web: x ({n})", "body": "Closes #1"} for n in range(50, 25, -1)
    ]
    lines = script.report(merged, bugs={1})
    assert "Fixes without the line (25):" in lines
    assert lines[-2:] == ["  #31  web: x (31)", "  ... and 5 more"]


def test_no_fix_at_all_divides_by_nothing(script: ModuleType) -> None:
    assert script.report([], bugs=set())[0] == "0 merged PRs, 0 of them fixes; 0 carry the line."
