"""Claims the fix of a red `integration` for one agent at a time (docs/adr/0001).

    uv run python scripts/claim_fix.py ISSUE --head integration-fix/NAME

One bad PR can fail several tests and open several issues over the same suspect window; agents
working them side by side would race to revert the same commit. So the claim is a draft PR
labelled `integration-fix`: while one is open, no second agent starts. The branch must already
be pushed with a commit of its own (an empty one will do), since GitHub opens no PR without one.
Its name starts with `integration-fix/`: a fix PR is known by that name as well as by its label,
because the label may reach a new PR a moment after the PR exists, and a claim made in that
moment must still be seen.

- An open fix PR that someone still works on refuses the claim (exit 1).
- A draft with no commit and no comment for TTL is taken for a crashed agent's: it is closed
  and the claim goes on.
- Two agents can both find no claim and both open one. So the open fix PRs are read again after
  the draft exists, and the higher-numbered one closes its own and gives way.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

BASE = "integration"
FIX = "integration-fix"
RED = "integration-red"
TTL = timedelta(minutes=60)
PREFIX = "integration-fix/"
# The open PRs are listed without their commits and comments, which are then read for the fix
# PRs alone: asked for 200 PRs at once, GitHub refuses the query as too large.
LISTED = "number,isDraft,createdAt,labels,headRefName"
TOUCHED = "commits,comments,state"

PR = dict[str, object]


def last_touched(pr: PR) -> datetime:
    times = [str(pr["createdAt"])]
    times += [str(commit["committedDate"]) for commit in pr["commits"]]  # type: ignore[union-attr]
    times += [str(comment["createdAt"]) for comment in pr["comments"]]  # type: ignore[union-attr]
    return max(datetime.fromisoformat(time) for time in times)


def abandoned(pr: PR, now: datetime) -> bool:
    return bool(pr["isDraft"]) and now - last_touched(pr) > TTL


def holder(prs: list[PR], now: datetime, mine: int | None = None) -> int | None:
    """The live fix PR that has the claim: any before a claim is made, a lower-numbered one
    than `mine` after."""
    live = [int(str(pr["number"])) for pr in prs if not abandoned(pr, now)]
    ahead = [number for number in live if mine is None or number < mine]
    return min(ahead, default=None)


def is_fix(pr: PR) -> bool:
    named = str(pr["headRefName"]).startswith(PREFIX)
    return named or FIX in {label["name"] for label in pr["labels"]}  # type: ignore[union-attr]


def gh(*args: str) -> str:
    done = subprocess.run(  # noqa: S603 (the user's gh, no shell)
        ["gh", *args],  # noqa: S607
        check=False,
        capture_output=True,
        text=True,
    )
    if done.returncode:
        sys.exit(f"gh {' '.join(args[:2])} failed: {done.stderr.strip()}")
    return done.stdout


def main(
    argv: list[str],
    run: Callable[..., str] = gh,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("issue", type=int)
    parser.add_argument("--head", required=True, help="the pushed branch that will hold the fix")
    args = parser.parse_args(argv)

    if not args.head.startswith(PREFIX):
        sys.exit(f"the branch of a fix must be named {PREFIX}NAME, not {args.head}")

    def open_fixes() -> list[PR]:
        found = run(
            "pr", "list", "--state", "open", "--base", BASE, "--limit", "200", "--json", LISTED
        )  # fmt: skip
        fixes = [
            pr | json.loads(run("pr", "view", str(pr["number"]), "--json", TOUCHED))
            for pr in json.loads(found)
            if is_fix(pr)
        ]
        # one that closed between the two reads holds no claim
        return [pr for pr in fixes if pr["state"] == "OPEN"]

    issue = json.loads(run("issue", "view", str(args.issue), "--json", "state,labels"))
    if issue["state"] != "OPEN" or RED not in {label["name"] for label in issue["labels"]}:
        sys.exit(f"#{args.issue} is not an open {RED} issue: nothing to claim")
    prs = open_fixes()
    for pr in prs:
        if abandoned(pr, clock()):
            minutes = int(TTL.total_seconds() // 60)
            note = f"No commit or comment for {minutes} minutes: another agent takes the fix over."
            run("pr", "close", str(pr["number"]), "--comment", note)
    claimed = holder(prs, clock())
    if claimed is not None:
        sys.exit(f"PR {claimed} already holds the fix: do not start a second one")
    url = run(
        "pr", "create", "--draft", "--base", BASE, "--head", args.head, "--label", FIX,
        "--title", f"ci: integration is green again (#{args.issue})",
        "--body", f"Fixes #{args.issue}",
    ).strip()  # fmt: skip
    mine = int(url.rsplit("/", 1)[1])
    first = holder(open_fixes(), clock(), mine)
    if first is not None:
        run("pr", "close", str(mine), "--comment", f"PR {first} claimed the fix first.")
        sys.exit(f"PR {first} claimed the fix first: PR {mine} is closed")
    print(url)


if __name__ == "__main__":
    main(sys.argv[1:])
