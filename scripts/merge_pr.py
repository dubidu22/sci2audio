"""The only way an agent merges a pull request (docs/adr/0001).

    uv run python scripts/merge_pr.py PR

It squashes the PR into `integration` when, read at this moment, all of these hold:

- the PR comes from this repository, not a fork (the owner merges those);
- it changes no file only the owner merges: `CLAUDE.md` and everything under `.claude/`, the
  rules and hooks agents work under;
- it targets `integration` and is not a draft;
- the gate is green on its head commit;
- the circuit breaker is closed, or the PR is a fix: labelled `integration-fix` and linked
  ("Fixes #N") to an open `integration-red` issue. A fix PR whose issue has closed is refused
  whatever the breaker says, so a late revert cannot undo a recovered branch;
- a `risk:high` PR carries two review comments by two reviewers for exactly this head commit.

The breaker is read here again because the gate ran when the PR was pushed, which can be before
the breaker opened. GitHub is told the head commit that was checked (`--match-head-commit`), so
a push between the checks and the merge stops the merge.

A review is a comment on the PR, by the owner's account, whose last line is the one a reviewer
subagent writes:

    <!-- independent-review sha=<head commit, 40 hex> reviewer=<name> -->

One comment is one review, so a marker quoted inside another comment counts for nothing, and
neither does a comment by another account or a hidden one. Every agent acts as the owner's
GitHub user, so this proves two reviews were recorded for this commit, not who wrote them; a
new push makes both void.

A fix PR names its issue on a line of its own ("Fixes #41"), as `scripts/claim_fix.py` writes
it; a sentence that merely mentions fixing an issue does not link it.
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
OWNER_ONLY = re.compile(r"CLAUDE\.md|\.claude/.*")  # the rules and hooks agents work under
GATE_WORKFLOW = "Gate"  # the workflow that owns that check; a like-named job elsewhere is not it
LINK = re.compile(r"(?:fix(?:e[sd])?|close[sd]?|resolve[sd]?):? #(\d+)\.?", re.IGNORECASE)
REVIEW = re.compile(r"<!-- independent-review sha=([0-9a-f]{40}) reviewer=(\S+) -->")
FIELDS = (
    "number,isCrossRepository,isDraft,baseRefName,headRefOid,labels,body,comments,files,"
    "statusCheckRollup"
)

PR = dict[str, object]
Issue = dict[str, object]


def labels(item: dict[str, object]) -> set[str]:
    return {str(label["name"]) for label in item["labels"]}  # type: ignore[union-attr]


def gate_is_green(pr: PR) -> bool:
    """The gate's latest run on the head commit succeeded. A commit can carry several runs of
    one check (a second trigger, a cancelled older run): the latest is the verdict."""
    runs = [
        check
        for check in pr["statusCheckRollup"]  # type: ignore[union-attr]
        if check.get("name") == GATE and check.get("workflowName") == GATE_WORKFLOW
    ]
    if not runs:
        return False
    latest = max(runs, key=lambda check: str(check.get("startedAt") or ""))
    return latest.get("conclusion") == "SUCCESS"


def reviewers(pr: PR) -> set[str]:
    """Who reviewed the head commit: one reviewer per comment, named on its last line."""
    found = set()
    for comment in pr["comments"]:  # type: ignore[union-attr]
        if comment.get("authorAssociation") != "OWNER" or comment.get("isMinimized"):
            continue
        lines = str(comment["body"]).strip().splitlines()
        marker = REVIEW.fullmatch(lines[-1].strip()) if lines else None
        if marker and marker[1] == pr["headRefOid"]:
            found.add(marker[2])
    return found


def linked(body: str) -> list[int]:
    """The issues the PR body names on a line of their own with a closing word."""
    found = (LINK.fullmatch(line.strip()) for line in body.splitlines())
    return [int(match[1]) for match in found if match]


def refusals(
    pr: PR, breaker_state: tuple[bool, str], issue_of: Callable[[int], Issue]
) -> list[str]:
    """Every reason not to merge; empty means merge. `issue_of` reads an issue's state and
    labels."""
    why = []
    if pr["isCrossRepository"]:
        why.append("the PR comes from a fork: the owner merges those")
    owners = [str(file["path"]) for file in pr["files"] if OWNER_ONLY.fullmatch(str(file["path"]))]  # type: ignore[union-attr]
    if owners:
        more = " and more" if len(owners) > 5 else ""
        why.append(
            f"the PR changes {', '.join(owners[:5])}{more}, which only the owner merges:"
            " tell the owner it is ready"
        )
    if pr["baseRefName"] != BASE:
        why.append(f"the PR targets {pr['baseRefName']}, not {BASE}")
    if pr["isDraft"]:
        why.append("the PR is a draft")
    if not gate_is_green(pr):
        why.append(f"the check {GATE!r} is not green on {pr['headRefOid']}")
    is_fix = FIX in labels(pr)
    if is_fix:  # only a fix PR's links are read: any other PR may mention what it likes
        issues = [issue_of(number) for number in linked(str(pr["body"]))]
        if not any(issue["state"] == "OPEN" and RED in labels(issue) for issue in issues):
            why.append(
                f"a {FIX} PR must link an open {RED} issue on a line of its own (Fixes #N);"
                " none is open"
            )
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
    done = subprocess.run(  # noqa: S603 (the user's gh, no shell)
        ["gh", *args],  # noqa: S607
        check=False,
        capture_output=True,
        text=True,
    )
    if done.returncode:  # gh's own words: a head that moved, a conflict, an unknown issue
        sys.exit(f"gh {' '.join(args[:2])} failed: {done.stderr.strip()}")
    return done.stdout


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
