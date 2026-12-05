"""`scripts/merge_pr.py`, the only way an agent merges (docs/adr/0001): no fork PR, no red or
missing gate, nothing but a live fix while the breaker is open, no fix whose issue has closed,
and the merge names the commit that was checked. No PR needs a review (#1641)."""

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
CLOSED = (False, "run 1 is green")
OPEN = (True, "runs 1 and 2 were both red")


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
        "statusCheckRollup": [gate()],
        "commits": [{"oid": HEAD, "messageHeadline": "A change", "messageBody": ""}],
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
        ".github/workflows/labeler.yml",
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
    body = "Closes #1440. Part of #1435.\n\nSee #7.\n\nCloses #1440\nfixes #12"
    MERGE.main(["7"], gh_for(pr(body=body), calls), lambda _repo: CLOSED)
    merge = calls[-1]
    assert merge[merge.index("--body") + 1] == "Closes #12\nCloses #1440"


def commit_text(body: str, commits: list[dict[str, str]] | None = None, **messages: str) -> str:
    """The squash commit's text for a PR body; `messages` are the commits GitHub knows, by sha."""
    calls: list[tuple[str, ...]] = []
    item = pr(body=body) if commits is None else pr(body=body, commits=commits)
    MERGE.main(["7"], gh_for(item, calls, messages), lambda _repo: CLOSED)
    return calls[-1][calls[-1].index("--body") + 1]


@pytest.mark.parametrize(
    "body",
    [
        "This does not fix #12 yet.\n\nCloses #1440",  # #1685: a sentence closed #12 at promotion
        "Closes #1440\n\n```\nCloses #12\n```",
        "Closes #1440\n\n> Fixes #12",
        "Closes #1440\n\n    Fixes #12",
        "Closes #1440\n\nFixes #12 later, in another PR",
    ],
)
def test_a_closing_word_outside_a_line_of_its_own_closes_nothing(body: str) -> None:
    """The promotion closes what the commit's lines name, so the commit names only what the
    body closes on a line of its own, as the promotion itself reads a line (#1685)."""
    assert commit_text(body) == "Closes #1440"


def test_one_closing_line_may_name_several_issues() -> None:
    assert commit_text("Closes #3, #1 and #2.") == "Closes #1\nCloses #2\nCloses #3"


OURS = "f" * 40
UNDONE = "c" * 40


def reverting(*shas: str) -> list[dict[str, str]]:
    return [
        {"oid": OURS, "messageHeadline": 'Revert "web: one"', "messageBody": ""},
        *(
            {"oid": f"{n}" * 40, "messageHeadline": "Revert", "messageBody": body}
            for n, body in enumerate(f"This reverts commit {sha}.\n" for sha in shas)
        ),
    ]


def test_a_revert_names_the_commit_it_undoes_and_the_issues_that_stay_open() -> None:
    """The promotion moves the undone commit too; this line keeps its closing lines from
    closing work that is gone (#1685)."""
    text = commit_text(
        "Reverts the culprit.\n\nFixes #41",
        reverting(UNDONE),
        **{UNDONE: "web: one (#12) (#30)\n\nCloses #12\nCloses #13"},
    )
    assert text == f"Closes #41\nReverts {UNDONE} (#12, #13)"


def test_a_reverted_commit_that_closed_nothing_is_named_alone() -> None:
    text = commit_text("Fixes #41", reverting(UNDONE), **{UNDONE: "docs: words (#31)"})
    assert text == f"Closes #41\nReverts {UNDONE}"


def test_a_revert_of_a_commit_of_the_pr_itself_names_nothing() -> None:
    """Undone before it ever reached integration: there is nothing to keep open."""
    assert commit_text("Closes #12", reverting(OURS)) == "Closes #12"


def test_a_revert_quoted_or_mentioned_in_a_commit_message_is_no_revert() -> None:
    commits = [
        {"oid": OURS, "messageHeadline": "fix", "messageBody": f"> This reverts commit {UNDONE}."},
        {"oid": "e" * 40, "messageHeadline": "fix", "messageBody": f"As {UNDONE} did."},
    ]
    assert commit_text("Closes #12", commits) == "Closes #12"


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


def test_a_risk_high_pr_merges_on_the_gate_alone() -> None:
    assert refusals(pr("risk:high")) == []
    assert refusals(pr("chore")) == []


def test_the_merge_command_asks_for_no_comments() -> None:
    assert "comments" not in MERGE.FIELDS


def test_every_reason_is_named_at_once() -> None:
    bad = pr("risk:high", isCrossRepository=True, isDraft=True, statusCheckRollup=[])
    assert len(refusals(bad, OPEN)) == 4


def gh_for(
    item: dict[str, object], calls: list[tuple[str, ...]], messages: dict[str, str] | None = None
):
    def run(*args: str) -> str:
        calls.append(args)
        if args[:2] == ("pr", "view"):
            return json.dumps(item)
        if args[:2] == ("repo", "view"):
            return json.dumps({"nameWithOwner": "o/r"})
        if args[0] == "api" and args[1].startswith("repos/o/r/commits/"):
            return (messages or {})[args[1].rsplit("/", 1)[1]] + "\n"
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
