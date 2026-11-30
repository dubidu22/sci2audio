"""`scripts/claim_fix.py` (docs/adr/0001): one fix agent at a time on a red `integration`. The
claim is a draft PR; a live one refuses a second, an abandoned one is closed and taken over,
and of two claims made at once the higher-numbered gives way."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import UTC, datetime, timedelta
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


CLAIM = load("scripts/claim_fix.py", "sci2audio_claim_fix")

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def ago(minutes: int) -> str:
    """GitHub's time format, with its Z."""
    return (NOW - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def pr(
    number: int,
    created: int,
    commit: int | None = None,
    comment: int | None = None,
    draft: bool = True,
    head: str = "integration-fix/other",
    labels: tuple[str, ...] = ("integration-fix",),
) -> dict[str, object]:
    """An open fix PR; the numbers are minutes ago."""
    return {
        "number": number,
        "isDraft": draft,
        "createdAt": ago(created),
        "commits": [] if commit is None else [{"committedDate": ago(commit)}],
        "comments": [] if comment is None else [{"createdAt": ago(comment)}],
        "headRefName": head,
        "state": "OPEN",
        "labels": [{"name": label} for label in labels],
    }


def test_a_draft_is_abandoned_only_after_the_ttl_without_commit_or_comment() -> None:
    assert CLAIM.abandoned(pr(50, created=61), NOW) is True
    assert CLAIM.abandoned(pr(50, created=59), NOW) is False
    assert CLAIM.abandoned(pr(50, created=300, commit=10), NOW) is False
    assert CLAIM.abandoned(pr(50, created=300, commit=200, comment=5), NOW) is False


def test_a_pr_marked_ready_is_never_taken_for_abandoned() -> None:
    assert CLAIM.abandoned(pr(50, created=300, draft=False), NOW) is False


def test_the_holder_is_the_lowest_live_fix_pr() -> None:
    prs = [pr(52, created=5), pr(50, created=10), pr(48, created=500)]
    assert CLAIM.holder(prs, NOW) == 50
    assert CLAIM.holder([pr(48, created=500)], NOW) is None


def test_after_a_claim_only_a_lower_numbered_live_pr_wins() -> None:
    prs = [pr(50, created=1), pr(52, created=1)]
    assert CLAIM.holder(prs, NOW, mine=52) == 50
    assert CLAIM.holder(prs, NOW, mine=50) is None


TOUCHED = ("commits", "comments", "state")


class Tracker:
    """gh, answering from a list of open fix PRs that `pr create` and `pr close` change."""

    def __init__(
        self, prs: list[dict[str, object]], rival: dict[str, object] | None = None
    ) -> None:
        self.prs = prs
        self.rival = rival  # a PR another agent opens at the same moment as ours
        self.calls: list[tuple[str, ...]] = []
        self.issue = {"state": "OPEN", "labels": [{"name": "integration-red"}]}

    def __call__(self, *args: str) -> str:
        self.calls.append(args)
        if args[:2] == ("issue", "view"):
            return json.dumps(self.issue)
        if args[:2] == ("pr", "list"):
            return json.dumps([{k: v for k, v in p.items() if k not in TOUCHED} for p in self.prs])
        if args[:2] == ("pr", "view"):
            (found,) = [p for p in self.prs if str(p["number"]) == args[2]]
            return json.dumps({k: found[k] for k in TOUCHED})
        if args[:2] == ("pr", "close"):
            self.prs = [p for p in self.prs if str(p["number"]) != args[2]]
        if args[:2] == ("pr", "create"):
            if self.rival:
                self.prs.append(self.rival)
            self.prs.append(pr(60, created=0))
            return "https://github.com/o/r/pull/60\n"
        return ""

    def did(self, *start: str) -> list[tuple[str, ...]]:
        return [call for call in self.calls if call[: len(start)] == start]


def claim(tracker: Tracker) -> None:
    CLAIM.main(["41", "--head", "integration-fix/41"], tracker, lambda: NOW)


def test_commits_and_comments_are_read_for_the_fix_prs_only() -> None:
    """Found in the rehearsal (#1439): asked for the commits and comments of every open PR at
    once, GitHub refuses the query as too large, and no fix could be claimed."""
    ordinary = pr(48, created=1, head="issue-7-something", labels=("chore",))
    tracker = Tracker([ordinary, pr(50, created=20, commit=3)])
    with pytest.raises(SystemExit):
        claim(tracker)
    for listing in tracker.did("pr", "list"):
        fields = listing[listing.index("--json") + 1].split(",")
        assert not set(fields) & set(TOUCHED)
    assert [call[2] for call in tracker.did("pr", "view")] == ["50"]


def test_a_fix_pr_that_closed_while_it_was_read_holds_no_claim() -> None:
    tracker = Tracker([pr(50, created=20, commit=3) | {"state": "CLOSED"}])
    claim(tracker)
    assert len(tracker.did("pr", "create")) == 1
    assert not tracker.did("pr", "close")


def test_a_free_claim_opens_a_draft_fix_pr_linked_to_the_issue(
    capsys: pytest.CaptureFixture[str],
) -> None:
    tracker = Tracker([])
    claim(tracker)
    (create,) = tracker.did("pr", "create")
    assert "--draft" in create
    assert create[create.index("--base") + 1] == "integration"
    assert create[create.index("--head") + 1] == "integration-fix/41"
    assert create[create.index("--label") + 1] == "integration-fix"
    assert create[create.index("--body") + 1] == "Fixes #41"
    assert not tracker.did("pr", "close")
    assert capsys.readouterr().out.strip() == "https://github.com/o/r/pull/60"


def test_a_live_fix_pr_refuses_a_second_claim() -> None:
    tracker = Tracker([pr(50, created=20, commit=3)])
    with pytest.raises(SystemExit) as stopped:
        claim(tracker)
    assert "PR 50" in str(stopped.value)
    assert not tracker.did("pr", "create")


def test_an_abandoned_draft_is_closed_and_the_claim_goes_on() -> None:
    tracker = Tracker([pr(50, created=200, commit=90)])
    claim(tracker)
    assert [call[2] for call in tracker.did("pr", "close")] == ["50"]
    assert len(tracker.did("pr", "create")) == 1


def test_of_two_claims_made_at_once_the_higher_numbered_closes_its_own() -> None:
    tracker = Tracker([], rival=pr(59, created=0))
    with pytest.raises(SystemExit) as stopped:
        claim(tracker)
    assert "PR 59" in str(stopped.value)
    assert [call[2] for call in tracker.did("pr", "close")] == ["60"]


def test_a_rival_whose_label_has_not_arrived_yet_is_still_seen() -> None:
    """The label can reach a new PR after the PR exists; the branch name is there at once."""
    tracker = Tracker([], rival=pr(59, created=0, labels=()))
    with pytest.raises(SystemExit):
        claim(tracker)
    assert [call[2] for call in tracker.did("pr", "close")] == ["60"]


def test_other_open_prs_into_integration_are_no_claim() -> None:
    tracker = Tracker([pr(50, created=1, head="issue-7-something", labels=("chore",))])
    claim(tracker)
    assert len(tracker.did("pr", "create")) == 1


def test_a_branch_without_the_fix_prefix_is_refused() -> None:
    tracker = Tracker([])
    with pytest.raises(SystemExit) as stopped:
        CLAIM.main(["41", "--head", "fix/red-41"], tracker, lambda: NOW)
    assert "integration-fix/" in str(stopped.value)
    assert not tracker.calls


def test_a_rival_that_opened_later_does_not_take_the_claim_away() -> None:
    tracker = Tracker([], rival=pr(61, created=0))
    claim(tracker)
    assert not tracker.did("pr", "close")


@pytest.mark.parametrize(
    "issue",
    [
        {"state": "CLOSED", "labels": [{"name": "integration-red"}]},
        {"state": "OPEN", "labels": [{"name": "bug"}]},
    ],
)
def test_only_an_open_red_issue_can_be_claimed(issue: dict[str, object]) -> None:
    tracker = Tracker([])
    tracker.issue = issue
    with pytest.raises(SystemExit):
        claim(tracker)
    assert not tracker.did("pr", "create")
