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


def marker(reviewer: str, sha: str = HEAD) -> str:
    return f"<!-- independent-review sha={sha} reviewer={reviewer} -->"


def review(reviewer: str, sha: str = HEAD, **changes: object) -> dict[str, object]:
    return {
        "body": f"Looks right.\n\n{marker(reviewer, sha)}\n",
        "authorAssociation": "OWNER",
        "isMinimized": False,
    } | changes


def gate(
    conclusion: str | None = "SUCCESS", started: str = "2026-12-01T10:00:00Z", **changes: object
):
    return {
        "name": "gate passed",
        "workflowName": "Gate",
        "conclusion": conclusion,
        "startedAt": started,
    } | changes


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
        "statusCheckRollup": [gate()],
    } | changes


def issues(**known: tuple[str, str]):
    """issue_of over `n41=("OPEN", "integration-red")`-style entries."""

    def issue_of(number: int) -> dict[str, object]:
        state, label = known[f"n{number}"]
        return {"state": state, "labels": [{"name": label}]}

    return issue_of


NO_ISSUES = issues()


ORDINARY = ["src/sci2audio/textprep/links.py", "docs/claude/notes.md"]


def refusals(
    item: dict[str, object], breaker=CLOSED, issue_of=NO_ISSUES, paths: list[str] | None = None
) -> list[str]:
    return MERGE.refusals(item, ORDINARY if paths is None else paths, breaker, issue_of)


def test_an_ordinary_pr_with_a_green_gate_merges() -> None:
    assert refusals(pr()) == []


def test_a_pr_from_a_fork_is_refused() -> None:
    (why,) = refusals(pr(isCrossRepository=True))
    assert "fork" in why


@pytest.mark.parametrize(
    "path",
    [
        "CLAUDE.md",
        ".claude/rules/project.md",
        ".claude/hooks/owner-merge-guard.py",
        "scripts/merge_pr.py",
        ".github/scripts/breaker.py",
        ".github/workflows/gate.yml",
        ".github/workflows/integration.yml",
        ".github/labeler.yml",
    ],
)
def test_a_pr_that_changes_what_decides_a_merge_is_the_owners_to_merge(path: str) -> None:
    """The rules and hooks agents work under, and the files that hold these very checks: a PR
    that could change them on the gate alone could take every other check away."""
    (why,) = refusals(pr(), paths=["README.md", path])
    assert path in why
    assert "only the owner merges" in why


def test_files_that_only_look_like_the_owners_are_not() -> None:
    paths = ["docs/CLAUDE.md", "src/.claude/x", "CLAUDE.md.bak", ".github/workflows/ci.yml"]
    assert refusals(pr(), paths=paths) == []


def test_the_changed_files_are_read_whole_and_a_moved_file_under_both_names() -> None:
    """`gh pr view` gives the first hundred files and a moved file's new name only, so a
    hook moved out of .claude/ or a 101st file would slip by."""
    calls: list[tuple[str, ...]] = []
    moved = "scripts/x.py\n.claude/hooks/owner-merge-guard.py\n"

    def run(*args: str) -> str:
        calls.append(args)
        if args[0] == "api":
            return moved
        return gh_for(pr(), [])(*args)

    with pytest.raises(SystemExit) as stopped:
        MERGE.main(["7"], run, lambda _repo: CLOSED)
    assert ".claude/hooks/owner-merge-guard.py" in str(stopped.value)
    (listing,) = [call for call in calls if call[0] == "api"]
    assert "--paginate" in listing
    assert "repos/o/r/pulls/7/files?per_page=100" in listing
    assert "previous_filename" in listing[-1]


def test_the_squash_commit_names_the_issues_the_pr_closes() -> None:
    """A PR into integration closes nothing by itself; the commit does when main moves."""
    calls: list[tuple[str, ...]] = []
    body = "Closes #1440. Part of #1435.\n\nSee #7; fixes #12 as well."
    MERGE.main(["7"], gh_for(pr(body=body), calls), lambda _repo: CLOSED)
    merge = calls[-1]
    assert merge[merge.index("--body") + 1] == "Closes #12\nCloses #1440"


def test_a_pr_that_closes_no_issue_gets_an_empty_commit_text() -> None:
    calls: list[tuple[str, ...]] = []
    MERGE.main(["7"], gh_for(pr(body="Part of #1435."), calls), lambda _repo: CLOSED)
    assert calls[-1][calls[-1].index("--body") + 1] == ""


def test_a_pr_into_main_is_refused() -> None:
    (why,) = refusals(pr(baseRefName="main"))
    assert "main" in why


def test_a_draft_is_refused() -> None:
    assert len(refusals(pr(isDraft=True))) == 1


@pytest.mark.parametrize(
    "checks",
    [
        [],
        [gate("FAILURE")],
        [gate(None, status="IN_PROGRESS")],
        [gate(name="CI passed")],
        [gate(workflowName="Some other workflow")],
        [gate("SUCCESS", "2026-12-01T10:00:00Z"), gate("FAILURE", "2026-12-01T10:05:00Z")],
        [gate("SUCCESS", "2026-12-01T10:00:00Z"), gate(None, "2026-12-01T10:05:00Z")],
        [{"context": "some status", "state": "SUCCESS"}],
    ],
)
def test_a_missing_red_or_running_gate_is_refused(checks: list[dict[str, object]]) -> None:
    (why,) = refusals(pr(statusCheckRollup=checks))
    assert "gate passed" in why
    assert HEAD in why


def test_the_latest_run_of_the_gate_decides_when_a_commit_carries_several() -> None:
    """A second trigger can leave a cancelled or skipped run of the same check behind."""
    checks = [
        gate("CANCELLED", "2026-12-01T10:00:00Z"),
        gate("SUCCESS", "2026-12-01T10:05:00Z"),
        gate("SKIPPED", "2026-12-01T09:00:00Z"),
    ]
    assert refusals(pr(statusCheckRollup=checks)) == []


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


@pytest.mark.parametrize(
    "body",
    [
        "This does not fix #41",
        "Fixes #41 and more",
        "See also: it never closes #41, sadly.",
        "> Fixes #41 (quoted from the issue) and so on",
    ],
)
def test_a_sentence_that_mentions_the_issue_is_no_link(body: str) -> None:
    fix = pr("integration-fix", body=body)
    assert len(refusals(fix, OPEN, issues(n41=("OPEN", "integration-red")))) == 1


def test_the_links_of_an_ordinary_pr_are_never_looked_up() -> None:
    """Its body may name any issue, also one that does not exist."""

    def never(number: int) -> dict[str, object]:
        raise AssertionError(f"issue {number} was looked up")

    assert MERGE.refusals(pr(body="Fixes #99999"), ORDINARY, CLOSED, never) == []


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


def test_two_markers_in_one_comment_are_one_review_at_most() -> None:
    both = {"body": f"> {marker('one')}\n\n`{marker('two')}`", "authorAssociation": "OWNER"}
    assert len(refusals(pr("risk:high", comments=[both]))) == 1
    last = {"body": f"{marker('one')}\n{marker('two')}", "authorAssociation": "OWNER"}
    (why,) = refusals(pr("risk:high", comments=[last]))
    assert "found: two" in why


def test_a_marker_quoted_in_another_comment_is_no_review() -> None:
    quoting = {"body": f"> {marker('two')}", "authorAssociation": "OWNER"}
    replying = {"body": f"As {marker('two')} said, fine.", "authorAssociation": "OWNER"}
    comments = [review("one"), quoting, replying]
    assert len(refusals(pr("risk:high", comments=comments))) == 1


def test_a_review_by_another_account_or_a_hidden_one_does_not_count() -> None:
    stranger = review("two", authorAssociation="NONE")
    hidden = review("two", isMinimized=True)
    assert len(refusals(pr("risk:high", comments=[review("one"), stranger, hidden]))) == 1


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
    assert calls[-1][:6] == ("pr", "merge", "7", "--squash", "--match-head-commit", HEAD)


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
