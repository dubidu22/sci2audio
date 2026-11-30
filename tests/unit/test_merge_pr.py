"""`scripts/merge_pr.py`, the only way an agent merges (docs/adr/0001): no fork PR, no red or
missing gate, nothing but a live fix while the breaker is open, no fix whose issue has closed,
no `risk:high` PR without two reviews of its head commit, and the merge names that commit."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


MERGE = load("scripts/merge_pr.py", "sci2audio_merge_pr")

HEAD = "a" * 40
OLD = "b" * 40
CLOSED = (False, "run 1 is green")
OPEN = (True, "runs 1 and 2 were both red")


def review(reviewer: str, sha: str = HEAD) -> dict[str, object]:
    return {"body": f"Looks right.\n\n<!-- independent-review sha={sha} reviewer={reviewer} -->"}


def pr(*labels: str, **changes: object) -> dict[str, object]:
    return {
        "number": 7,
        "isCrossRepository": False,
        "isDraft": False,
        "baseRefName": "integration",
        "headRefOid": HEAD,
        "labels": [{"name": label} for label in labels],
        "body": "A change.",
        "comments": [],
        "statusCheckRollup": [{"name": "gate passed", "conclusion": "SUCCESS"}],
    } | changes


def issues(**known: tuple[str, str]):
    """issue_of over `n41=("OPEN", "integration-red")`-style entries."""

    def issue_of(number: int) -> dict[str, object]:
        state, label = known[f"n{number}"]
        return {"state": state, "labels": [{"name": label}]}

    return issue_of


NO_ISSUES = issues()


def refusals(item: dict[str, object], breaker=CLOSED, issue_of=NO_ISSUES) -> list[str]:
    return MERGE.refusals(item, breaker, issue_of)


def test_an_ordinary_pr_with_a_green_gate_merges() -> None:
    assert refusals(pr()) == []


def test_a_pr_from_a_fork_is_refused() -> None:
    (why,) = refusals(pr(isCrossRepository=True))
    assert "fork" in why


def test_a_pr_into_main_is_refused() -> None:
    (why,) = refusals(pr(baseRefName="main"))
    assert "main" in why


def test_a_draft_is_refused() -> None:
    assert len(refusals(pr(isDraft=True))) == 1


@pytest.mark.parametrize(
    "checks",
    [
        [],
        [{"name": "gate passed", "conclusion": "FAILURE"}],
        [{"name": "gate passed", "conclusion": None, "status": "IN_PROGRESS"}],
        [{"name": "CI passed", "conclusion": "SUCCESS"}],
        [{"context": "some status", "state": "SUCCESS"}],
    ],
)
def test_a_missing_red_or_running_gate_is_refused(checks: list[dict[str, object]]) -> None:
    (why,) = refusals(pr(statusCheckRollup=checks))
    assert "gate passed" in why
    assert HEAD in why


def test_an_ordinary_pr_is_refused_while_the_breaker_is_open() -> None:
    (why,) = refusals(pr(), OPEN)
    assert "runs 1 and 2 were both red" in why


def test_a_fix_for_an_open_red_issue_merges_while_the_breaker_is_open() -> None:
    fix = pr("integration-fix", body="Reverts #30.\n\nFixes #41")
    assert refusals(fix, OPEN, issues(n41=("OPEN", "integration-red"))) == []


@pytest.mark.parametrize("word", ["fix", "Fixed", "closes", "Resolves"])
def test_the_link_reads_every_closing_word(word: str) -> None:
    fix = pr("integration-fix", body=f"{word} #41")
    assert refusals(fix, OPEN, issues(n41=("OPEN", "integration-red"))) == []


def test_the_fix_label_alone_does_not_pass_an_open_breaker() -> None:
    (why,) = refusals(pr("integration-fix"), OPEN)
    assert "Fixes #N" in why


def test_a_fix_linked_to_an_issue_of_another_kind_is_refused() -> None:
    fix = pr("integration-fix", body="Fixes #12")
    assert len(refusals(fix, OPEN, issues(n12=("OPEN", "bug")))) == 1


def test_a_fix_whose_issue_has_closed_is_refused_even_with_the_breaker_closed() -> None:
    """The branch recovered: a late revert would undo a working state."""
    fix = pr("integration-fix", body="Fixes #41")
    assert len(refusals(fix, CLOSED, issues(n41=("CLOSED", "integration-red")))) == 1


def test_a_risk_high_pr_needs_two_reviews_of_its_head_commit() -> None:
    assert len(refusals(pr("risk:high"))) == 1
    assert len(refusals(pr("risk:high", comments=[review("one")]))) == 1
    assert refusals(pr("risk:high", comments=[review("one"), review("two")])) == []


def test_two_comments_by_one_reviewer_are_one_review() -> None:
    (why,) = refusals(pr("risk:high", comments=[review("one"), review("one")]))
    assert "found: one" in why


def test_a_review_of_an_older_commit_does_not_count() -> None:
    comments = [review("one"), review("two", OLD)]
    assert len(refusals(pr("risk:high", comments=comments))) == 1


def test_a_pr_without_the_risk_label_needs_no_review() -> None:
    assert refusals(pr("chore")) == []


def test_every_reason_is_named_at_once() -> None:
    bad = pr("risk:high", isCrossRepository=True, isDraft=True, statusCheckRollup=[])
    assert len(refusals(bad, OPEN)) == 5


def gh_for(item: dict[str, object], calls: list[tuple[str, ...]]):
    def run(*args: str) -> str:
        calls.append(args)
        if args[:2] == ("pr", "view"):
            return json.dumps(item)
        if args[:2] == ("repo", "view"):
            return json.dumps({"nameWithOwner": "o/r"})
        return ""

    return run


def test_the_merge_squashes_and_names_the_head_commit_that_was_checked() -> None:
    calls: list[tuple[str, ...]] = []
    asked: list[str] = []

    def read_breaker(repo: str) -> tuple[bool, str]:
        asked.append(repo)
        return CLOSED

    MERGE.main(["7"], gh_for(pr(), calls), read_breaker)
    assert asked == ["o/r"]
    assert calls[-1] == ("pr", "merge", "7", "--squash", "--match-head-commit", HEAD)


def test_a_refused_pr_is_not_merged_and_the_script_fails() -> None:
    calls: list[tuple[str, ...]] = []
    with pytest.raises(SystemExit) as stopped:
        MERGE.main(["7"], gh_for(pr(), calls), lambda _repo: OPEN)
    assert "circuit breaker is open" in str(stopped.value)
    assert not [call for call in calls if call[:2] == ("pr", "merge")]


@pytest.mark.parametrize("argv", [[], ["7", "8"], ["--admin"], ["7; rm"]])
def test_anything_but_one_pr_number_is_refused(argv: list[str]) -> None:
    with pytest.raises(SystemExit):
        MERGE.main(argv, gh_for(pr(), []), lambda _repo: CLOSED)
