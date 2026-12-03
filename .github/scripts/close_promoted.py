"""Closes the issues that the commits of a promotion name (docs/adr/0001, #1562).

    python3 -I .github/scripts/close_promoted.py

The merge command writes `Closes #N` into each squash commit so that the issue closes when
`main` moves. GitHub has not acted on those words for any promotion's push (the promotion
App may write contents and workflow files and nothing else, so it may not close an issue).
So the promote job does it itself, once `main` has moved: for
each commit between the old and the new `main`, every open issue that a closing line of its
message names is closed with a comment naming the commit.

A closing line starts in the first column with a closing word (close, fix, resolve, with -s
or -d, any case, a colon allowed) followed by one or more issue numbers (`#1, #2 and #3`);
what follows the numbers is not read. A line inside a code fence, a quoted line and an
indented line are not closing lines: a revert that quotes the message it undoes must not
close that commit's issue. Where the rule is in doubt it leaves the issue open, which a
person sees and mends with one click.

An issue already closed, a number that is a pull request and a number that does not exist
are skipped. Nothing here can fail the job: `main` has moved, and whatever could not be
closed is listed in the job's summary for the owner.

REPO, FROM (the old `main`), SHA (the new one), RUN_URL and GH_TOKEN come from the
environment. Standard library, git and gh only.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass

WORD = r"(?:fix(?:e[sd])?|close[sd]?|resolve[sd]?):?"
NUMBER = r"#(\d+)(?!\w)"
FIRST = re.compile(rf"{WORD}[ \t]+{NUMBER}", re.IGNORECASE)
NEXT = re.compile(
    rf"(?:[ \t]*,[ \t]*(?:and[ \t]+)?|[ \t]+and[ \t]+|[ \t]+)(?:{WORD}[ \t]+)?{NUMBER}",
    re.IGNORECASE,
)
FENCE = re.compile(r" {0,3}(?:```|~~~)")
GONE = ("HTTP 404", "HTTP 410")  # never existed, or was deleted

Run = Callable[..., str]


class GhError(Exception):
    """What gh said when it failed."""


@dataclass(frozen=True)
class Result:
    number: int
    outcome: str  # closed, skipped or failed
    why: str = ""


def closed_issues(message: str) -> list[int]:
    """The issues the closing lines of one commit message name, each once, in order."""
    numbers: set[int] = set()
    fenced = False
    for line in message.splitlines():
        if FENCE.match(line):
            fenced = not fenced
            continue
        found = None if fenced else FIRST.match(line)
        while found:
            numbers.add(int(found[1]))
            found = NEXT.match(line, found.end())
    return sorted(numbers)


def commits(log: str) -> list[tuple[str, str]]:
    """(commit, message) for each record of `git log -z --format=%H%n%B`."""
    pairs = (record.split("\n", 1) for record in log.split("\x00") if record.strip())
    return [(pair[0].strip(), pair[1] if len(pair) > 1 else "") for pair in pairs]


def named(history: list[tuple[str, str]]) -> dict[int, list[str]]:
    """Each issue the promotion's commits close, with the commits that name it."""
    issues: dict[int, list[str]] = {}
    for commit, message in history:
        for number in closed_issues(message):
            issues.setdefault(number, []).append(commit)
    return dict(sorted(issues.items()))


def close(
    issues: dict[int, list[str]], *, repo: str, sha: str, run_url: str, run: Run
) -> list[Result]:
    """Closes each issue that is open, and says what became of every one. No issue's trouble
    stops the next."""
    results = []
    for number, holders in issues.items():
        try:
            # the REST endpoint answers for a pull request too and marks it as one, and it
            # needs no more than the right to read issues
            issue = json.loads(run("api", f"repos/{repo}/issues/{number}"))
            if "pull_request" in issue:
                results.append(Result(number, "skipped", "a pull request"))
            elif issue["state"] != "open":
                results.append(Result(number, "skipped", "already closed"))
            else:
                plural = len(holders) > 1
                note = (
                    f"Closed by the promotion: `main` moved to {sha} ([run]({run_url})) and"
                    f" now holds {', '.join(holders)}, whose message{'s' if plural else ''}"
                    f" close{'' if plural else 's'} this issue."
                )
                run("issue", "close", str(number), "-R", repo, "--comment", note)
                results.append(Result(number, "closed"))
        except GhError as error:
            if any(code in str(error) for code in GONE):
                results.append(Result(number, "skipped", "no such issue"))
            else:
                results.append(Result(number, "failed", str(error)))
        except (ValueError, TypeError, KeyError) as error:  # an answer that is no issue
            results.append(Result(number, "failed", f"unreadable answer: {error!r}"))
    return results


def summary(results: list[Result]) -> str:
    if not results:
        return "The promoted commits name no issue to close.\n"
    lines = []
    done = [f"#{result.number}" for result in results if result.outcome == "closed"]
    if done:
        lines.append("Closed: " + ", ".join(done))
    skipped = [f"#{r.number} ({r.why})" for r in results if r.outcome == "skipped"]
    if skipped:
        lines.append("Named by a commit and left as it is: " + ", ".join(skipped))
    failed = [result for result in results if result.outcome == "failed"]
    if failed:
        lines.append("Could not be closed, although `main` holds the commit: close by hand.")
        lines += [f"- #{result.number}: {result.why}" for result in failed]
    return "\n".join(lines) + "\n"


def gh(*args: str) -> str:
    done = subprocess.run(  # noqa: S603 (gh of the runner, no shell)
        ["gh", *args],  # noqa: S607
        check=False,
        capture_output=True,
        text=True,
    )
    if done.returncode:
        raise GhError(done.stderr.strip() or f"gh {' '.join(args[:2])} failed")
    return done.stdout


def git(*args: str) -> str:
    return subprocess.run(  # noqa: S603 (git of the runner, no shell)
        ["git", *args],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    ).stdout


def main(run: Run = gh, git: Run = git) -> None:
    env = os.environ
    try:
        log = git("log", "-z", "--reverse", "--format=%H%n%B", f"{env['FROM']}..{env['SHA']}")
        results = close(
            named(commits(log)), repo=env["REPO"], sha=env["SHA"], run_url=env["RUN_URL"], run=run
        )
        text = summary(results)
    except Exception as error:  # main has moved: nothing here may fail the job
        detail = getattr(error, "stderr", None) or error
        text = f"The issues of the promoted commits could not be closed: {detail}\n"
        text += "Close them by hand.\n"
    print(text, end="")
    target = env.get("GITHUB_STEP_SUMMARY")
    if target:
        with open(target, "a", encoding="utf-8") as out:
            out.write(text)


if __name__ == "__main__":
    main()
