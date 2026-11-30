"""Says whether the circuit breaker on `integration` is open (docs/adr/0001).

    python3 .github/scripts/breaker.py

Open means: only a fix PR may merge into `integration`. The breaker opens when the latest full
run there broke outside the tests (nothing can be trusted until it builds again) or when the
latest two were red, and closes with the next green run. Nothing is stored: the state is read
from the finished runs each time, so it cannot stick open and needs no write permission.

Counted are the finished runs of the full-run workflow on `integration` that a push or a run by
hand started; a cancelled run says nothing about the code and is skipped. REPO and GH_TOKEN come
from the environment. It runs on the runner's own Python, with only the standard library and gh.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable

WORKFLOW = "integration.yml"
BRANCH = "integration"
EVENTS = ("push", "workflow_dispatch")
NO_VERDICT = ("cancelled", "skipped")
FAILED = ("failure", "timed_out")
TEST_JOBS = ("tests (", "browser (")  # how the names of the jobs that run tests start
# Jobs that only act on the others' results. None of them opens the breaker: "CI passed" fails
# whenever a test does, `report` talks to the GitHub API, and a failed `promote` leaves
# `integration` as good as it was (the promote job itself asks the owner to look, ADR 0001).
AFTER = ("CI passed", "report", "promote")

Run = dict[str, object]
Job = dict[str, object]


def gh_api(path: str) -> str:
    return subprocess.run(  # noqa: S603 (gh of the runner, no shell)
        ["gh", "api", "--paginate", "--slurp", path],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def fetch_runs(repo: str) -> list[Run]:
    path = f"repos/{repo}/actions/workflows/{WORKFLOW}/runs"
    pages = json.loads(gh_api(f"{path}?branch={BRANCH}&status=completed&per_page=20"))
    return pages[0]["workflow_runs"] if pages else []


def fetch_jobs(repo: str, run_id: object) -> list[Job]:
    pages = gh_api(f"repos/{repo}/actions/runs/{run_id}/jobs?filter=latest&per_page=100")
    return [job for page in json.loads(pages) for job in page["jobs"]]


def counted(runs: list[Run]) -> list[Run]:
    """The runs that say something about the code on `integration`, newest first."""
    kept = [
        run
        for run in runs
        if run["head_branch"] == BRANCH
        and run["event"] in EVENTS
        and run["status"] == "completed"
        and run["conclusion"] not in NO_VERDICT
    ]
    return sorted(kept, key=lambda run: str(run["created_at"]), reverse=True)


def failed_jobs(jobs: list[Job]) -> list[str]:
    return [
        str(job["name"])
        for job in jobs
        if job["conclusion"] in FAILED and str(job["name"]) not in AFTER
    ]


def is_test_job(name: str) -> bool:
    return name.startswith(TEST_JOBS)


def verdict(run: Run, jobs_of: Callable[[object], list[Job]]) -> tuple[str, list[str]]:
    """green, red (tests failed) or broken (it failed outside the tests), and the jobs to blame.

    The run's own conclusion is not enough: it is also red when only `report` or `promote`
    failed, which says nothing about the code (a GitHub API blip, a promotion to look at), so
    such a run counts as green here. A red run that started no job at all, as with a workflow
    file GitHub cannot read, is broken.
    """
    if run["conclusion"] == "success":
        return "green", []
    jobs = jobs_of(run["id"])
    if not jobs:
        return "broken", ["no job started"]
    failed = failed_jobs(jobs)
    outside = [name for name in failed if not is_test_job(name)]
    if outside:
        return "broken", outside
    return ("red", failed) if failed else ("green", [])


def state(runs: list[Run], jobs_of: Callable[[object], list[Job]]) -> tuple[bool, str]:
    """(open, why). `jobs_of` gives the jobs of a run id; it is asked only for runs that did
    not end in success, and for at most the latest two."""
    verdicts = counted(runs)
    if not verdicts:
        return False, "no finished run on integration yet"
    latest = verdicts[0]
    kind, blamed = verdict(latest, jobs_of)
    if kind == "green":
        return False, f"run {latest['id']} is green"
    if kind == "broken":
        return True, f"run {latest['id']} broke outside the tests: {', '.join(blamed)}"
    if len(verdicts) > 1 and verdict(verdicts[1], jobs_of)[0] != "green":
        return True, f"runs {verdicts[1]['id']} and {latest['id']} were both red"
    return False, f"run {latest['id']} is red, the one before it was green"


def read(repo: str) -> tuple[bool, str]:
    return state(fetch_runs(repo), lambda run_id: fetch_jobs(repo, run_id))


def main() -> None:
    is_open, why = read(os.environ["REPO"])
    print(f"{'open' if is_open else 'closed'}: {why}")
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as file:
            file.write(f"open={'true' if is_open else 'false'}\n")


if __name__ == "__main__":
    main()
