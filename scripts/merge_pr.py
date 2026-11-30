"""The only way an agent merges a pull request (docs/adr/0001).

    uv run python scripts/merge_pr.py PR

It squashes the PR into `integration` when, read at this moment, all of these hold:

- the PR comes from this repository, not a fork (the owner merges those);
- it targets `integration` and is not a draft;
- the gate is green on its head commit;
- the circuit breaker is closed, or the PR is a fix: labelled `integration-fix` and linked
  ("Fixes #N") to an open `integration-red` issue. A fix PR whose issue has closed is refused
  whatever the breaker says, so a late revert cannot undo a recovered branch;
- a `risk:high` PR carries two review comments by two reviewers for exactly this head commit.

The breaker is read here again because the gate ran when the PR was pushed, which can be before
the breaker opened. GitHub is told the head commit that was checked (`--match-head-commit`), so
a push between the checks and the merge stops the merge.

A review comment ends with the line a reviewer subagent writes:

    <!-- independent-review sha=<head commit, 40 hex> reviewer=<name> -->

Every agent acts as the same GitHub user, so this proves two reviews were recorded for this
commit, not who wrote them; a new push makes both void.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".github" / "scripts"))
import breaker

BASE = "integration"
GATE = "gate passed"  # the required check on integration; its name must not change
FIX = "integration-fix"
RED = "integration-red"
RISK = "risk:high"
REVIEWS = 2
LINK = re.compile(r"\b(?:fix(?:e[sd])?|close[sd]?|resolve[sd]?)\s+#(\d+)", re.IGNORECASE)
REVIEW = re.compile(r"<!-- independent-review sha=([0-9a-f]{40}) reviewer=(\S+) -->")
FIELDS = (
    "number,isCrossRepository,isDraft,baseRefName,headRefOid,labels,body,comments,statusCheckRollup"
)

PR = dict[str, object]
Issue = dict[str, object]


def labels(item: dict[str, object]) -> set[str]:
    return {str(label["name"]) for label in item["labels"]}  # type: ignore[union-attr]


def gate_is_green(pr: PR) -> bool:
    checks = [c for c in pr["statusCheckRollup"] if c.get("name") == GATE]  # type: ignore[union-attr]
    return bool(checks) and all(check.get("conclusion") == "SUCCESS" for check in checks)


def reviewers(pr: PR) -> set[str]:
    """Who reviewed the head commit, by the marker in the PR's comments."""
    found = set()
    for comment in pr["comments"]:  # type: ignore[union-attr]
        for sha, reviewer in REVIEW.findall(str(comment["body"])):
            if sha == pr["headRefOid"]:
                found.add(reviewer)
    return found


def refusals(
    pr: PR, breaker_state: tuple[bool, str], issue_of: Callable[[int], Issue]
) -> list[str]:
    """Every reason not to merge; empty means merge. `issue_of` reads an issue's state and
    labels."""
    why = []
    if pr["isCrossRepository"]:
        why.append("the PR comes from a fork: the owner merges those")
    if pr["baseRefName"] != BASE:
        why.append(f"the PR targets {pr['baseRefName']}, not {BASE}")
    if pr["isDraft"]:
        why.append("the PR is a draft")
    if not gate_is_green(pr):
        why.append(f"the check {GATE!r} is not green on {pr['headRefOid']}")
    linked = [issue_of(int(number)) for number in LINK.findall(str(pr["body"]))]
    fixes_red = any(issue["state"] == "OPEN" and RED in labels(issue) for issue in linked)
    is_fix = FIX in labels(pr)
    if is_fix and not fixes_red:
        why.append(f"a {FIX} PR must link an open {RED} issue (Fixes #N); none is open")
    is_open, reason = breaker_state
    if is_open and not is_fix:
        why.append(f"the circuit breaker is open ({reason}): only a {FIX} PR may merge")
    if RISK in labels(pr):
        seen = reviewers(pr)
        if len(seen) < REVIEWS:
            names = ", ".join(sorted(seen)) or "none"
            why.append(
                f"a {RISK} PR needs {REVIEWS} reviews of {pr['headRefOid']} by different"
                f" reviewers; found: {names}"
            )
    return why


def gh(*args: str) -> str:
    return subprocess.run(  # noqa: S603 (the user's gh, no shell)
        ["gh", *args],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def main(
    argv: list[str],
    run: Callable[..., str] = gh,
    read_breaker: Callable[[str], tuple[bool, str]] = breaker.read,
) -> None:
    if len(argv) != 1 or not argv[0].isdigit():
        sys.exit("usage: merge_pr.py PR")
    number = argv[0]
    pr = json.loads(run("pr", "view", number, "--json", FIELDS))
    repo = json.loads(run("repo", "view", "--json", "nameWithOwner"))["nameWithOwner"]
    why = refusals(
        pr,
        read_breaker(repo),
        lambda issue: json.loads(run("issue", "view", str(issue), "--json", "state,labels")),
    )
    if why:
        sys.exit(f"PR {number} is not merged:\n" + "\n".join(f"- {reason}" for reason in why))
    run("pr", "merge", number, "--squash", "--match-head-commit", str(pr["headRefOid"]))
    print(f"PR {number} is merged into {BASE} at {pr['headRefOid']}.")


if __name__ == "__main__":
    main(sys.argv[1:])
