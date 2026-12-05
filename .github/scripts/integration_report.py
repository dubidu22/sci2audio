"""Turns a finished full run on `integration` into issues a fix agent can pick up (docs/adr/0001).

    python3 .github/scripts/integration_report.py JUNIT_DIR
    python3 .github/scripts/integration_report.py --promotion failed|done
    python3 .github/scripts/integration_report.py --promoted OLD_MAIN

A red run opens one issue per failing test, the same test on three systems being one issue, or
one umbrella issue when the run broke outside the tests, when a test job failed without naming a
test (GitHub's job results are checked against the JUnit files), or when more than MANY tests
failed: a broken build is one problem, not forty. An open issue for the same failure gets a
comment instead of a twin. Each issue lists the suspect window, the commits between the last
green state (`main`) and the red commit, one per merged PR. A job GitHub never
started for want of a runner is no failure of the code: the owner gets one issue for it, with
no suspect window. A green run closes every such issue
and every open fix PR, so a late revert cannot land after the branch recovered. Tests that
failed and then passed on their one rerun are noted in one standing issue, which feeds the
quarantine rule (D-374).

JUNIT_DIR holds each leg's `--junitxml` file, its suite named after the leg's job. The report
runs only for a run that was not cancelled: a cancelled run says nothing about the code.

The second form is the promote job's: a promotion that failed opens one issue for the owner
(`ready-for-human`), a later failure adds a comment to it, and a promotion that worked closes
it; WHY says what failed.

The third form is the promote job's too, after `main` has moved from OLD_MAIN to SHA: it closes
every open issue that a closing line of a promoted commit names, with a comment naming the
commits. GitHub does not do this for the promotion's push (#1562). A commit that a later promoted
commit reverts ("Reverts <hash>", written by merge_pr.py) closes nothing: its work is not on
`main` (#1685). What it did is written to
the job's summary; an issue it could not close makes it exit 1 after trying the rest.

REPO, RUN_ID, SHA, RUN_URL and GH_TOKEN come from the environment. Standard library and gh only.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import breaker

RED = "integration-red"
FLAKES = "integration-flakes"
FIX = "integration-fix"
READY = "ready-for-agent"
UMBRELLA = "umbrella"
MANY = 10  # more failing tests than this is one outage, not that many bugs
FLAKES_MARK = "<!-- integration-flakes -->"
PROMOTION_MARK = "<!-- integration-promotion -->"
NO_RUNNER_MARK = "<!-- integration-no-runner -->"
HUMAN = "ready-for-human"
TITLE = 250  # GitHub takes 256 characters
BODY = 60_000  # GitHub takes 65,536
CUT = "\n\n(cut: too long for GitHub)"
TRIES = 3  # a job that just ended can still read in_progress for a moment
WAIT = 10  # seconds between tries

# A closing line is a line of its own: a closing word, then one or more issue numbers of this
# repository, and nothing else. merge_pr.py writes exactly such lines into the squash commit.
_WORD = r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?"
CLOSING_LINE = re.compile(
    rf" {{0,3}}{_WORD} +#\d+(?:(?:, ?and | and |, ?)(?:{_WORD} +)?#\d+)*\.?\s*", re.IGNORECASE
)
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
# merge_pr.py writes this line into a revert's squash commit: the commit it undoes, then the
# issues that commit closed, for the reader. The promotion goes by the hash alone.
REVERTS_LINE = re.compile(r"Reverts ([0-9a-f]{7,40})(?: \(#\d+(?:, #\d+)*\))?\s*")
SKIPPED = {"closed": "closed already", "pull request": "a pull request", "missing": "missing"}

Issue = dict[str, object]
Commit = tuple[str, str, str]  # short hash, subject, body


@dataclass(frozen=True)
class Action:
    kind: str  # create, comment, close or close_pr
    number: int | None = None
    title: str = ""
    body: str = ""
    labels: tuple[str, ...] = field(default=())


def mark(key: str) -> str:
    """The hidden line that finds a failure's issue again. A test id can hold any character,
    so its digest is written, never the id itself."""
    digest = hashlib.sha256(key.encode()).hexdigest()[:16]
    return f"<!-- integration-red: {digest} -->"


def read_junit(files: Iterable[Path]) -> tuple[set[str], set[str], set[str]]:
    """(failed, flaky, legs with a failure) over every leg's file. A test is its class name and
    its name; a leg is its <testsuite> name, which each job sets to its own job name
    (`junit_suite_name`), so a file can be matched to the job that wrote it.

    pytest-rerunfailures writes a rerun test as a second <testcase> of the same name: both
    without <failure> when the rerun passed, the last with one when it failed again. So a test
    failed where any of its entries carries a failure or error, and was flaky where one file
    lists it more than once and no file holds a failure of it: a flake is only ever a test whose
    last try passed. The count is per file: the same test once in each of three legs ran once
    three times, it was not rerun.
    """
    failed: set[str] = set()
    rerun: set[str] = set()
    red_legs: set[str] = set()
    for file in files:
        tries: Counter[str] = Counter()
        for suite in ET.parse(file).getroot().iter("testsuite"):  # noqa: S314
            for case in suite.iter("testcase"):
                test = f"{case.get('classname')}::{case.get('name')}"
                tries[test] += 1
                if case.find("failure") is not None or case.find("error") is not None:
                    failed.add(test)
                    red_legs.add(str(suite.get("name")))
        rerun |= {test for test, count in tries.items() if count > 1}
    return failed, rerun - failed, red_legs


def clipped(text: str, limit: int) -> str:
    """GitHub refuses a longer title or body, and a large outage is when the list is long."""
    return text if len(text) <= limit else text[: limit - len(CUT)] + CUT


def listed(items: Iterable[str]) -> str:
    return "\n".join(f"- `{item}`" for item in items)


def red_body(key: str, what: str, window: list[str], sha: str, run_url: str) -> str:
    suspects = listed(window) if window else "- none found: `main` already holds this commit"
    return "\n".join(
        [
            mark(key),
            # the list of failures is the part that can grow without end; the window and the
            # steps below it must survive the cut
            clipped(what, BODY - 10_000),
            "",
            f"Red commit: `{sha}` ([run]({run_url}))",
            "",
            "## Suspect window",
            "",
            "The commits on `integration` since the last green state (`main`), one per merged PR:",
            "",
            suspects,
            "",
            "## What to do",
            "",
            "Claim it with `scripts/claim_fix.py`, find the commit by bisecting over the window,",
            "then revert it; fix forward only when a one-line fix is plain from the log.",
        ]
    )


def find(issues: list[Issue], marker: str) -> int | None:
    for issue in issues:
        if marker in str(issue["body"]):
            return int(str(issue["number"]))
    return None


def plan(
    *,
    failed: set[str],
    flaky: set[str],
    failed_jobs: list[str],
    red_legs: set[str],
    no_runner: list[str],
    issues: list[Issue],
    fix_prs: list[int],
    window: list[str],
    sha: str,
    run_url: str,
) -> list[Action]:
    """What to write to the tracker. `issues` are the open ones labelled RED, FLAKES or HUMAN.

    `failed_jobs` are the run's jobs that did not pass, as GitHub reports them, and `red_legs`
    the jobs whose JUnit file names a failure. A test job that failed without such a file (it
    crashed in setup, at import or collection, was cancelled, timed out, or failed in a later
    step) is a failure no test issue would show, so the run then gets the umbrella issue,
    whatever other legs reported.

    `no_runner` are the jobs GitHub never started. They are no failure of the code: the owner
    gets one issue with no suspect window, since there is nothing to bisect. The run is then
    neither green (nothing is closed) nor, for these jobs, red; unless the only such job is
    the macOS leg, without which the run is green and `main` moves (`breaker.SPARE`).
    """
    actions: list[Action] = []
    waiting = find(issues, NO_RUNNER_MARK)
    every_waiting = [
        int(str(issue["number"])) for issue in issues if NO_RUNNER_MARK in str(issue["body"])
    ]
    blocking = [name for name in no_runner if name not in breaker.SPARE]
    if not failed and not failed_jobs and not blocking:
        note = f"`integration` is green again at `{sha}` ([run]({run_url}))."
        red = [i for i in issues if RED in i["labels"]]  # type: ignore[operator]
        actions += [Action("close", int(str(issue["number"])), body=note) for issue in red]
        if not no_runner:  # with the macOS leg still missing, the owner's issue stays open
            runners = note + " Every job got a runner."
            actions += [Action("close", number, body=runners) for number in every_waiting]
        late = note + " A fix that lands now would undo a working state: closed unmerged."
        actions += [Action("close_pr", number, body=late) for number in sorted(fix_prs)]
    elif failed or failed_jobs:
        outside = [name for name in failed_jobs if not breaker.is_test_job(name)]
        silent = [n for n in failed_jobs if breaker.is_test_job(n) and n not in red_legs]
        if outside or silent or len(failed) > MANY:
            what = "\n\n".join(
                part
                for part in (
                    "The full run on `integration` is broken as a whole.",
                    "Failed jobs:\n\n" + listed(sorted(failed_jobs)) if failed_jobs else "",
                    "Of these, failed without naming a test:\n\n" + listed(sorted(silent))
                    if silent
                    else "",
                    f"Failing tests ({len(failed)}):\n\n" + listed(sorted(failed))
                    if failed
                    else "",
                )
                if part
            )
            wanted = [(UMBRELLA, "integration is broken", what)]
        else:
            wanted = [
                (test, f"integration: {test} fails", f"The test `{test}` fails on `integration`.")
                for test in sorted(failed)
            ]
        for key, title, what in wanted:
            body = red_body(key, what, window, sha, run_url)
            number = find(issues, mark(key))
            if number is None:
                title = clipped(title, TITLE)
                actions.append(Action("create", title=title, body=body, labels=(RED, READY)))
            else:
                actions.append(Action("comment", number, body="Red again.\n\n" + body))
    if no_runner:
        text = "\n".join(
            [
                f"GitHub started no runner for these jobs of the full run at `{sha}`"
                f" ([run]({run_url})):",
                "",
                listed(sorted(no_runner)),
                "",
                # the same run can also hold a real failure, which has its own issue
                "Other jobs of this run failed as well; they have their own issue, and for"
                " them the run counts as red."
                if failed or failed_jobs
                else "Nothing was tested there, so `main` did not move. Nothing in the code"
                " failed: the run does not count toward the circuit breaker and there is"
                " nothing to bisect."
                if blocking
                else "Every other job passed, so `main` moves without it (the promote job of"
                " the same run says whether it did): what moves has not run on macOS. The"
                " next run that gets a macOS runner tests it, and closes this issue.",
                "The next merge starts a new run; to try at once, start the workflow"
                " Integration by hand on the branch `integration`.",
            ]
        )
        if waiting is None:
            title = "integration: a job of the full run got no runner"
            body = f"{NO_RUNNER_MARK}\n{text}"
            actions.append(Action("create", title=title, body=body, labels=(HUMAN,)))
        else:
            actions.append(Action("comment", waiting, body="Again. " + text))
    if flaky:
        seen = f"Failed, then passed on the rerun, at `{sha}` ([run]({run_url})):\n\n"
        seen = clipped(seen + listed(sorted(flaky)), BODY - 1_000)
        number = find(issues, FLAKES_MARK)
        if number is None:
            intro = "Tests that failed once and passed on their rerun on `integration` (D-374)."
            body = f"{FLAKES_MARK}\n{intro}\n\n{seen}"
            title = "Flakes seen on integration"
            actions.append(Action("create", title=title, body=body, labels=(FLAKES,)))
        else:
            actions.append(Action("comment", number, body=seen))
    return actions


def promotion_plan(
    issues: list[Issue], *, failed: bool, why: str, sha: str, run_url: str
) -> list[Action]:
    """What the promote job writes. `issues` are the open ones labelled HUMAN."""
    number = find(issues, PROMOTION_MARK)
    if not failed:
        note = f"`main` moved to `{sha}` ([run]({run_url}))."
        return [] if number is None else [Action("close", number, body=note)]
    text = f"`main` could not be moved to `{sha}` ([run]({run_url})): {why}"
    if number is not None:
        return [Action("comment", number, body="Again. " + text)]
    body = "\n".join(
        [
            PROMOTION_MARK,
            text,
            "",
            "`integration` is as good as it was and merging goes on; the next green run tries",
            "again and moves `main` past this commit. If `main` holds a commit `integration`",
            "does not, no promotion can work until that is undone.",
        ]
    )
    title = "integration: main could not be moved to a green commit"
    return [Action("create", title=title, body=body, labels=(HUMAN,))]


def outside_code(message: str) -> Iterator[str]:
    """The message's lines that are not inside a fenced code block, fence lines left out."""
    fence = ""  # the marker that opened the code block this line is in
    for line in message.splitlines():
        marker = FENCE.match(line)
        if marker and not fence:
            fence = marker[1]
        elif marker and marker[1].startswith(fence):  # the same sign, at least as long
            fence = ""
        elif not fence:
            yield line


def closing_numbers(message: str) -> list[int]:
    """The issues a commit message closes, in the order it names them. A closing word in a
    sentence, in a code block or in a quoted message (a revert quoting what it undoes) names
    none: a link that is missed costs a click, an issue closed by mistake hides open work."""
    numbers = [
        int(number)
        for line in outside_code(message)
        if CLOSING_LINE.fullmatch(line)
        for number in re.findall(r"#(\d+)", line)
    ]
    return list(dict.fromkeys(numbers))


def reverted_hashes(message: str) -> list[str]:
    """The commits a commit message says it reverts, on a line of its own (#1685)."""
    found = (REVERTS_LINE.fullmatch(line) for line in outside_code(message))
    return [match[1] for match in found if match]


def undone(commits: list[Commit]) -> set[str]:
    """The short hashes of the commits a later one of them reverts. Read from the newest back,
    so a revert that is itself reverted undoes nothing. A hash of a commit this promotion does
    not move is ignored: the fix flow reverts within the window since main."""
    gone: set[str] = set()
    hashes: list[str] = []  # the reverts read so far, all of newer commits
    for short, subject, body in reversed(commits):
        if any(full.startswith(short) for full in hashes):
            gone.add(short)
        else:
            hashes += reverted_hashes(f"{subject}\n\n{body}")
    return gone


def close_promoted(
    commits: Iterable[Commit],
    *,
    run_url: str,
    look: Callable[[int], str],
    close: Callable[[int, str], None],
) -> tuple[list[str], bool]:
    """Closes the open issues the promoted commits name. Returns what happened, one line per
    issue, and whether any could not be closed; no issue's trouble stops the next one."""
    commits = list(commits)
    gone = undone(commits)
    named: dict[int, list[str]] = {}
    for short, subject, body in commits:
        for number in closing_numbers(f"{subject}\n\n{body}"):
            named.setdefault(number, [])
            if short not in gone:
                named[number].append(f"- `{short}` {subject}")
    lines, failed = [], False
    for number, by in named.items():
        if not by:
            lines.append(f"#{number} left open: only reverted commits name it.")
            continue
        try:
            state = look(number)
            if state == "open":
                note = f"On `main` ([run]({run_url})):\n\n" + "\n".join(by)
                close(number, clipped(note, BODY))
                lines.append(f"Closed #{number}.")
            else:
                lines.append(f"#{number} is {SKIPPED[state]}: left alone.")
        except RuntimeError as problem:
            failed = True
            lines.append(f"#{number} could not be closed: {problem}")
    return lines or ["The promoted commits name no issue to close."], failed


def quiet_gh(*args: str) -> subprocess.CompletedProcess[str]:
    """gh without the exit on a failure: the caller reads what went wrong."""
    return subprocess.run(  # noqa: S603 (gh of the runner, no shell)
        ["gh", *args],  # noqa: S607
        check=False,
        capture_output=True,
        text=True,
    )


def issue_state(
    repo: str, number: int, run: Callable[..., subprocess.CompletedProcess[str]] = quiet_gh
) -> str:
    """open, closed, pull request or missing. GitHub numbers issues and PRs in one row, and
    answers for a PR here too."""
    done = run(
        "api", f"repos/{repo}/issues/{number}", "--jq", r'"\(.state) \(has("pull_request"))"'
    )
    if done.returncode:
        if "HTTP 404" in done.stderr or "HTTP 410" in done.stderr:
            return "missing"
        raise RuntimeError(done.stderr.strip())
    state, _, is_pr = done.stdout.strip().partition(" ")
    if state not in ("open", "closed") or is_pr not in ("true", "false"):
        raise RuntimeError(f"gh answered {done.stdout.strip()!r}")
    return "pull request" if is_pr == "true" else state


def promoted_commits(old: str, sha: str) -> list[Commit]:
    log = subprocess.run(  # noqa: S603 (git of the runner, no shell)
        ["git", "log", "--reverse", "--format=%h%x1f%s%x1f%b%x1e", f"{old}..{sha}"],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    # at most two cuts: a body may hold anything, the separator too
    cut = (entry.strip("\n").split("\x1f", 2) for entry in log.split("\x1e") if entry.strip())
    return [(short, subject, body) for short, subject, body in cut]


def gh(*args: str) -> str:
    done = subprocess.run(  # noqa: S603 (gh of the runner, no shell)
        ["gh", *args],  # noqa: S607
        check=False,
        capture_output=True,
        text=True,
    )
    if done.returncode:
        sys.exit(f"gh {' '.join(args[:2])} failed: {done.stderr.strip()}")
    return done.stdout


def apply(action: Action, repo: str, run: Callable[..., str] = gh) -> None:
    number = str(action.number)
    if action.kind == "create":
        labels = [part for label in action.labels for part in ("--label", label)]
        run("issue", "create", "-R", repo, "--title", action.title, "--body", action.body, *labels)
    elif action.kind == "comment":
        run("issue", "comment", number, "-R", repo, "--body", action.body)
    elif action.kind == "close":
        run("issue", "close", number, "-R", repo, "--comment", action.body)
    elif action.kind == "close_pr":
        run("pr", "close", number, "-R", repo, "--comment", action.body)
    else:
        raise ValueError(action.kind)


def open_issues(repo: str, label: str) -> list[Issue]:
    raw = gh(
        "issue", "list", "-R", repo, "--state", "open", "--label", label, "--limit", "200",
        "--json", "number,body,labels",
    )  # fmt: skip
    return [
        issue | {"labels": [entry["name"] for entry in issue["labels"]]}
        for issue in json.loads(raw)
    ]


def settled_jobs(
    repo: str,
    run_id: str,
    get: Callable[[str, object], list[breaker.Job]] = breaker.fetch_jobs,
    wait: Callable[[float], None] = time.sleep,
) -> list[breaker.Job]:
    """The run's jobs once every job this report waits for has finished. One still running
    after the last try is left as it reads, and so counts as not passed."""
    jobs = get(repo, run_id)
    for _ in range(TRIES - 1):
        if all(job["status"] == "completed" or job["name"] in breaker.AFTER for job in jobs):
            break
        wait(WAIT)
        jobs = get(repo, run_id)
    return jobs


def main() -> None:
    env = os.environ
    repo, sha = env["REPO"], env["SHA"]
    if sys.argv[1] == "--promotion":
        if sys.argv[2:] not in (["failed"], ["done"]):
            sys.exit("usage: integration_report.py --promotion failed|done")
        actions = promotion_plan(
            open_issues(repo, HUMAN),
            failed=sys.argv[2] == "failed",
            why=env.get("WHY", "see the run's log"),
            sha=sha,
            run_url=env["RUN_URL"],
        )
        for action in actions:
            print(action.kind, action.number or "", action.title)
            apply(action, repo, gh)
        return
    if sys.argv[1] == "--promoted":
        if len(sys.argv) != 3:
            sys.exit("usage: integration_report.py --promoted OLD_MAIN")

        def close(number: int, body: str) -> None:
            done = quiet_gh("issue", "close", str(number), "-R", repo, "--comment", body)
            if done.returncode:
                raise RuntimeError(done.stderr.strip())

        lines, trouble = close_promoted(
            promoted_commits(sys.argv[2], sha),
            run_url=env["RUN_URL"],
            look=lambda number: issue_state(repo, number, quiet_gh),
            close=close,
        )
        print("\n".join(lines))
        if env.get("GITHUB_STEP_SUMMARY"):
            with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
                summary.write("\n".join(lines) + "\n")
        sys.exit(1 if trouble else 0)
    failed, flaky, red_legs = read_junit(sorted(Path(sys.argv[1]).rglob("*.xml")))
    settled = settled_jobs(repo, env["RUN_ID"])
    jobs = breaker.failed_jobs(settled)
    log = subprocess.run(  # noqa: S603 (git of the runner, no shell)
        ["git", "log", "--format=%h %s", f"origin/main..{sha}"],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    prs = gh("pr", "list", "-R", repo, "--state", "open", "--label", FIX, "--json", "number")
    # an issue carrying both labels is listed twice and must be acted on once
    issues = {
        issue["number"]: issue
        for label in (RED, FLAKES, HUMAN)
        for issue in open_issues(repo, label)
    }
    actions = plan(
        failed=failed,
        flaky=flaky,
        failed_jobs=jobs,
        red_legs=red_legs,
        no_runner=breaker.without_runner(settled),
        issues=list(issues.values()),
        fix_prs=[pr["number"] for pr in json.loads(prs)],
        window=log.splitlines(),
        sha=sha,
        run_url=env["RUN_URL"],
    )
    for action in actions:
        print(action.kind, action.number or "", action.title)
        apply(action, repo, gh)


if __name__ == "__main__":
    main()
