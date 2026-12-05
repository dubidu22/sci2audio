"""Fails the nightly when pull requests wait too long for "gate passed" (#1131, #1464).

    python3 .github/scripts/pr_wait.py

Reads the newest completed pull-request runs of the gate workflow through the REST API (GH_TOKEN
and REPO from the environment) until RUNS of them have a finished "gate passed", looking at no
more than one page of LOOK_AT runs and none from before SINCE, and writes the median wait to
the job summary. Above the budget it exits 1, so the nightly goes red and a person decides
what to cut; the script has no right to write anything, so it opens no issue itself. It runs
on the runner's own Python, with only the standard library and the gh CLI, like ci_passed.py.
"""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

# Since the cutover a PR into integration waits for the gate, not for CI (ADR 0001); the
# gate took under two minutes on most PRs of the rehearsal (#1464).
BUDGET = 3.0
RUNS = 20  # the median of 20 is not moved by one slow runner
LOOK_AT = 100  # one API page; cancelled runs leave fewer than that to count
# The cutover (#1465): the gate's runs before it were the rehearsal's, which no PR waited for.
# Older than the 20th run, it changes nothing.
SINCE = datetime(2026, 11, 30, 21, 15, tzinfo=UTC)
WORKFLOW = "gate.yml"
SELF = "gate passed"  # the one check the ruleset on integration requires
WAITED = ("success", "failure")  # a red run kept the author waiting just as long

Run = dict[str, object]
Job = dict[str, object]


def gh(path: str) -> object:
    out = subprocess.run(  # noqa: S603 (gh of the runner, no shell)
        ["gh", "api", path],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return json.loads(out)


def fetch_runs(repo: str) -> list[Run]:
    path = f"repos/{repo}/actions/workflows/{WORKFLOW}/runs"
    answer = gh(f"{path}?event=pull_request&status=completed&per_page={LOOK_AT}")
    return answer["workflow_runs"]  # type: ignore[index]


def fetch_jobs(repo: str, run_id: object) -> list[Job]:
    """The jobs of the run's latest attempt, which run_started_at also belongs to."""
    answer = gh(f"repos/{repo}/actions/runs/{run_id}/jobs?filter=latest&per_page=100")
    return answer["jobs"]  # type: ignore[index]


def moment(stamp: object) -> datetime:
    return datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))


def minutes_to_gate_passed(run: Run, jobs: list[Job]) -> float | None:
    """Minutes from the start of the run's latest attempt to the end of its "gate passed", or
    None for a run a newer push cancelled. "gate passed" runs `if: always()`, so a cancelled
    run still has one, red: its end is the next push, not a wait for the gate."""
    if run["conclusion"] not in WAITED:
        return None
    done = next((job for job in jobs if job["name"] == SELF), None)
    if done is None or done["status"] != "completed" or done["conclusion"] not in WAITED:
        return None
    return (moment(done["completed_at"]) - moment(run["run_started_at"])).total_seconds() / 60


def verdict(waits: list[float]) -> tuple[float, bool]:
    """The median wait and whether it is within the budget; the median, so that one runner
    slow to start raises no alarm."""
    median = statistics.median(waits)
    return median, median <= BUDGET


def main(
    runs: Callable[[str], list[Run]] = fetch_runs,
    jobs: Callable[[str, object], list[Job]] = fetch_jobs,
) -> None:
    repo = os.environ["REPO"]
    waits: list[float] = []
    for run in runs(repo):
        if moment(run["run_started_at"]) < SINCE:
            break
        minutes = minutes_to_gate_passed(run, jobs(repo, run["id"]))
        if minutes is not None:
            waits.append(minutes)
        if len(waits) == RUNS:
            break
    if not waits:
        sys.exit(f"no pull-request run since {SINCE:%Y-%m-%d %H:%M} UTC has a finished {SELF!r}")
    median, within = verdict(waits)
    line = (
        f"Pull requests: median {median:.2f} min to {SELF!r} over the last {len(waits)} runs "
        f"since {SINCE:%Y-%m-%d %H:%M} UTC "
        f"(budget {BUDGET:g} min; runs cancelled by a newer push left out)."
    )
    print(line)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
        summary.write(line + "\n")
    if not within:
        sys.exit(
            f"median wait {median:.2f} min to {SELF!r} over {len(waits)} runs is above the "
            f"budget of {BUDGET:g} min: open a speed issue under #1131"
        )


if __name__ == "__main__":
    main()
