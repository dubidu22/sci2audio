"""The only way an agent merges a pull request (docs/adr/0001).

    uv run python scripts/merge_pr.py PR

It squashes the PR into `integration` when, read at this moment, all of these hold:

- the PR comes from this repository, not a fork (the owner merges those);
- it changes no file only the owner merges: the rules and hooks agents work under (`CLAUDE.md`,
  `.claude/`) and the files that decide what merges and what moves `main` (this script, the
  breaker, the gate, the full run with its promotion, the labeler). A file moved away from
  such a path counts too;
- it targets `integration` and is not a draft;
- the gate is green on its head commit;
- the circuit breaker is closed, or the PR is a fix: labelled `integration-fix` and linked
  ("Fixes #N") to an open `integration-red` issue. A fix PR whose issue has closed is refused
  whatever the breaker says, so a late revert cannot undo a recovered branch.

No PR needs a review to merge, a `risk:high` one neither: the gate and the full run on
`integration` decide (#1641).

The breaker is read here again because the gate ran when the PR was pushed, which can be before
the breaker opened. GitHub is told the head commit that was checked (`--match-head-commit`), so
a push between the checks and the merge stops the merge.

A fix PR names its issue on a line of its own ("Fixes #41"), as `scripts/claim_fix.py` writes
it; a sentence that merely mentions fixing an issue does not link it. The squash commit's
closing lines are read the same way, with the promotion's own reader (#1685).

A revert made with `git revert` is named in the squash commit ("Reverts <hash> (#12)"): the
promotion moves the undone commit too, and that line keeps its closing lines from closing
issues whose work is gone (#1685).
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
from integration_report import closing_numbers

BASE = "integration"
GATE = "gate passed"  # the required check on integration; its name must not change
FIX = "integration-fix"
RED = "integration-red"
# What only the owner merges. The second group is here because a PR that could change these
# files on the gate alone could take every other check away, this list included.
OWNER_ONLY = re.compile(
    r"CLAUDE\.md|\.claude/.*"
    r"|scripts/merge_pr\.py|\.github/scripts/breaker\.py|\.github/labeler\.yml"
    r"|\.github/workflows/(gate|integration|labeler)\.yml"
)
GATE_WORKFLOW = "Gate"  # the workflow that owns that check; a like-named job elsewhere is not it
# what `git revert` writes into the commit it makes; a quote of it starts with "> "
REVERTS = re.compile(r"^This reverts commit ([0-9a-f]{7,40})\b", re.MULTILINE)
FIELDS = (
    "number,isCrossRepository,isDraft,baseRefName,headRefOid,labels,body,statusCheckRollup,commits"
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


def linked(body: str) -> list[int]:
    """The issues the PR body names on a line of their own with a closing word, outside code,
    read as the promotion reads a commit, so both close the same issues."""
    return closing_numbers(body)


def refusals(
    pr: PR, paths: list[str], breaker_state: tuple[bool, str], issue_of: Callable[[int], Issue]
) -> list[str]:
    """Every reason not to merge; empty means merge. `paths` are the PR's changed files, each
    moved file under its old and its new path; `issue_of` reads an issue's state and labels."""
    why = []
    if pr["isCrossRepository"]:
        why.append("the PR comes from a fork: the owner merges those")
    owners = sorted({path for path in paths if OWNER_ONLY.fullmatch(path)})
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
    return why


def reverted(pr: PR) -> list[str]:
    """The commits the PR's own commits revert, not counting one of the PR's own."""
    commits: list[dict[str, str]] = pr["commits"]  # type: ignore[assignment]
    ours = [str(commit["oid"]) for commit in commits]
    found = (sha for commit in commits for sha in REVERTS.findall(commit["messageBody"]))
    undone = (sha for sha in found if not any(oid.startswith(sha) for oid in ours))
    return list(dict.fromkeys(undone))


def commit_text(pr: PR, message_of: Callable[[str], str]) -> str:
    """The squash commit's text: one "Closes #N" for each issue the PR body closes on a line of
    its own, then one "Reverts <hash> (#N, ...)" for each commit it reverts, with the issues
    that commit closed; `message_of` reads a commit's message. GitHub ignores the PR's own
    closing words when the PR targets a branch other than the default one; the promotion reads
    these lines in the commits it moves and closes the issues when main moves (#1562). The
    revert line carries no closing word: a reader that went by the word would close the very
    issues the revert leaves open."""
    lines = [f"Closes #{number}" for number in sorted(set(linked(str(pr["body"]))))]
    for sha in reverted(pr):
        numbers = ", ".join(f"#{number}" for number in closing_numbers(message_of(sha)))
        lines.append(f"Reverts {sha} ({numbers})" if numbers else f"Reverts {sha}")
    return "\n".join(lines)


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
    # every changed file, not the first hundred `gh pr view` gives, and a moved file's old path
    files = run(
        "api", "--paginate", f"repos/{repo}/pulls/{number}/files?per_page=100",
        "--jq", ".[] | .filename, (.previous_filename // empty)",
    )  # fmt: skip
    why = refusals(
        pr,
        files.split(),
        read_breaker(repo),
        lambda issue: json.loads(run("issue", "view", str(issue), "--json", "state,labels")),
    )
    if why:
        sys.exit(f"PR {number} is not merged:\n" + "\n".join(f"- {reason}" for reason in why))
    text = commit_text(
        pr, lambda sha: run("api", f"repos/{repo}/commits/{sha}", "--jq", ".commit.message")
    )
    run(
        "pr", "merge", number, "--squash", "--match-head-commit", str(pr["headRefOid"]),
        "--body", text,
    )  # fmt: skip
    print(f"PR {number} is merged into {BASE} at {pr['headRefOid']}.")


if __name__ == "__main__":
    main(sys.argv[1:])
