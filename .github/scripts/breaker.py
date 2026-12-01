"""Says whether the circuit breaker on `integration` is open (docs/adr/0001).

    python3 .github/scripts/breaker.py
    python3 .github/scripts/breaker.py --may-promote

The second form is the promote job's: with RUN_ID in the environment it says whether this run
may move `main`, and writes `promote=true` or `promote=false` to GITHUB_OUTPUT.

In the gate, with PR_HEAD, PR_LABELS (a JSON list) and PR_FORK in the environment, it fails
while the breaker is open unless the PR is a fix: labelled `integration-fix`, or from a branch
of this repository named `integration-fix/...`.

Open means: only a fix PR may merge into `integration`. The breaker opens when the latest full
run there broke outside the tests (nothing can be trusted until it builds again) or when the
latest two were red, and closes with the next green run. Nothing is stored: the state is read
from the finished runs each time, so it cannot stick open and needs no write permission. A run
whose only trouble is a job GitHub never started gives no verdict and is looked past; when
that job is the macOS leg alone, the run is green.

Counted are the finished runs of the full-run workflow on `integration` that a push or a run by
hand started; a cancelled run says nothing about the code and is skipped. REPO and GH_TOKEN come
from the environment. It runs on the runner's own Python, with only the standard library and gh.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable

WORKFLOW = "integration.yml"
BRANCH = "integration"
EVENTS = ("push", "workflow_dispatch")
NO_VERDICT = ("cancelled", "skipped")
# One page of the newest finished runs, the most GitHub gives at once. Runs cancelled while
# they waited and runs without a verdict fill it without saying anything, so after a runner
# outage of about a day with steady merging the last verdict falls off the page and the
# breaker reads closed: accepted, since by then a person is looking at the outage.
LATEST = 100
PASSED = ("success", "skipped", "neutral")
# The one job a full run can do without when GitHub gives it no runner. macOS runners were
# missing in nine full runs out of twelve on 30 Nov 2026, and main stood still through both
# runs after the cutover; Colin decided that day that main then moves on Linux and Windows,
# and the next run with a macOS runner tests what moved.
SPARE = ("tests (macos-latest)",)
CI_PASSED = "CI passed"
REPORTED = "reported only"  # as in ci_passed.py: Firefox and WebKit, skipped off a PR
# The legs a promotion without macOS must still see, so that a short answer of the API, or a
# leg dropped from the matrix, cannot pass for a run that tested less.
MUST_RUN = (
    "tests (ubuntu-latest, 1/3)",
    "tests (ubuntu-latest, 2/3)",
    "tests (ubuntu-latest, 3/3)",
    "tests (windows-latest)",
    "tests (ubuntu-latest, py3.13)",
    "browser (Linux, Chromium, 1/3)",
    "browser (Linux, Chromium, 2/3)",
    "browser (Linux, Chromium, 3/3)",
    "lint and layers",
    "licences",
    "security",
    "types (pyright)",
)
TRIES = 3  # reads of the API before giving up
WAIT = 5  # seconds between them
NO_USE = re.compile(r"HTTP 40[134]")  # not found, forbidden, unauthorised
TEST_JOBS = ("tests (", "browser (")  # how the names of the jobs that run tests start
# Jobs that only act on the others' results. None of them opens the breaker: "CI passed" fails
# whenever a test does, `report` talks to the GitHub API, and a failed `promote` leaves
# `integration` as good as it was (the promote job itself asks the owner to look, ADR 0001).
# "full run" is the job that calls the CI workflow; its result only repeats its jobs' results.
AFTER = ("CI passed", "report", "promote", "full run")
FIX = "integration-fix"
PREFIX = "integration-fix/"

Run = dict[str, object]
Job = dict[str, object]


def call_gh(*args: str) -> tuple[int, str, str]:
    done = subprocess.run(  # noqa: S603 (gh of the runner, no shell)
        ["gh", "api", *args],  # noqa: S607
        check=False,
        capture_output=True,
        text=True,
    )
    return done.returncode, done.stdout, done.stderr


def gh_api(
    *args: str,
    call: Callable[..., tuple[int, str, str]] = call_gh,
    wait: Callable[[float], None] = time.sleep,
) -> str:
    """A read of the GitHub API, tried again when it fails: in the rehearsal (#1439) a
    connection dropped mid-read, and in the gate that one drop would have failed a PR's check
    until someone ran it again."""
    for attempt in range(1, TRIES + 1):
        code, out, err = call(*args)
        if not code:
            return out
        if NO_USE.search(err):  # GitHub answered, and would answer the same again
            break
        if attempt < TRIES:
            wait(WAIT)
    sys.exit(f"gh api {args[-1]} failed: {err.strip()}")


def fetch_runs(repo: str) -> list[Run]:
    path = f"repos/{repo}/actions/workflows/{WORKFLOW}/runs"
    found = gh_api(f"{path}?branch={BRANCH}&status=completed&per_page={LATEST}")
    return json.loads(found)["workflow_runs"]


def fetch_jobs(repo: str, run_id: object) -> list[Job]:
    path = f"repos/{repo}/actions/runs/{run_id}/jobs?filter=latest&per_page=100"
    return [
        job for page in json.loads(gh_api("--paginate", "--slurp", path)) for job in page["jobs"]
    ]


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


def leaf(name: object) -> str:
    """A job's own name. GitHub lists a job of a called workflow as "caller / job"; the tools
    and the JUnit files know it by the name it has in its own workflow."""
    return str(name).rsplit(" / ", 1)[-1]


def no_runner(job: Job) -> bool:
    """GitHub gave the job up without ever starting it: "The job was not acquired by Runner".
    It ends `cancelled`, on no runner and with no step. In the rehearsal (#1439) this happened
    to the macOS leg of three runs out of seven.

    A job cancelled before it started for another reason looks the same. In a full run that
    cannot hide a failure: the legs do not stop each other (`fail-fast: false`, which a test
    holds), a run cancelled as a whole is not counted at all, and a job that failed keeps the
    run red whatever its neighbours read as."""
    return job["conclusion"] == "cancelled" and not job.get("runner_id") and job.get("steps") == []


def without_runner(jobs: list[Job]) -> list[str]:
    """The jobs that never started for want of a runner, by their own names."""
    return [leaf(job["name"]) for job in jobs if leaf(job["name"]) not in AFTER and no_runner(job)]


def blocking_without_runner(jobs: list[Job]) -> list[str]:
    """The jobs without a runner that a run cannot do without: all but the macOS leg."""
    return [name for name in without_runner(jobs) if name not in SPARE]


def may_promote(jobs: list[Job], attempt: int = 1) -> tuple[bool, str]:
    """May a finished full run move `main`? This is the one barrier in front of `main`, so it
    says yes only to what it can see whole.

    Without the macOS exception it is the rule "CI passed" already holds: that job is there
    and succeeded. With it, every job the run must have is there, each one but the macOS leg
    succeeded, and that leg never got a runner; and it is the run's first attempt, since a
    leg cancelled by a person while it waited looks the same and a rerun of this job alone
    would then promote a cancelled run.
    """
    named = {leaf(job["name"]): job for job in jobs}
    passed = named.get(CI_PASSED)
    if passed is None or passed["status"] != "completed":
        return False, f"the job {CI_PASSED!r} has not finished or is not listed"
    missing = [name for name in MUST_RUN if name not in named]
    if missing:
        return False, f"these jobs are not listed: {', '.join(missing)}"
    spared = [name for name in without_runner(jobs) if name in SPARE]
    if not spared:
        if passed["conclusion"] == "success":
            return True, "every job passed"
        return False, f"{CI_PASSED!r} did not succeed"
    if attempt != 1:
        return False, "a rerun does not promote without the macOS leg"
    for name, job in named.items():
        if name in AFTER or name in spared:
            continue
        skipped_by_design = job["conclusion"] == "skipped" and REPORTED in name
        if job["status"] != "completed" or not (
            job["conclusion"] == "success" or skipped_by_design
        ):
            return False, f"{name} did not pass: {job['status']}, {job['conclusion']}"
    return True, f"every job passed but {', '.join(spared)}, which got no runner"


def failed_jobs(jobs: list[Job]) -> list[str]:
    """The jobs that did not pass, by their own names. A job cancelled while it ran counts, and
    so does one that has not finished when it is read: its result is not known to be good. A
    job that never got a runner does not: nothing ran, so nothing failed (`without_runner`)."""
    return [
        leaf(job["name"])
        for job in jobs
        if leaf(job["name"]) not in AFTER
        and not no_runner(job)
        and (job["status"] != "completed" or job["conclusion"] not in PASSED)
    ]


def is_test_job(name: str) -> bool:
    return name.startswith(TEST_JOBS)


def verdict(run: Run, jobs_of: Callable[[object], list[Job]]) -> tuple[str, list[str]]:
    """green, red (tests failed), broken (it failed outside the tests) or none, and the jobs
    to blame.

    The run's own conclusion is not enough: it is also red when only `report` or `promote`
    failed, which says nothing about the code (a GitHub API blip, a promotion to look at), so
    such a run counts as green here. A red run that started no job at all, as with a workflow
    file GitHub cannot read, is broken. A run whose only trouble is a job that got no runner
    gives no verdict: it was not fully tested, so it is not green and promotes nothing, and
    nothing in the code failed, so it is not red either. The macOS leg is the exception
    (SPARE): without it the run is green and moves `main`.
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
    if failed:
        return "red", failed
    unstarted = blocking_without_runner(jobs)
    return ("none", unstarted) if unstarted else ("green", [])


def state(runs: list[Run], jobs_of: Callable[[object], list[Job]]) -> tuple[bool, str]:
    """(open, why). `jobs_of` gives the jobs of a run id; it is asked only for runs that did
    not end in success, newest first, until two runs with a verdict are found."""
    judged: list[tuple[Run, str, list[str]]] = []
    for run in counted(runs):
        kind, blamed = verdict(run, jobs_of)
        if kind == "none":
            continue
        judged.append((run, kind, blamed))
        if kind != "red" or len(judged) == 2:
            break
    if not judged:
        return False, "no finished run on integration says anything about the code yet"
    latest, kind, blamed = judged[0]
    newer = counted(runs).index(latest)
    past = f" ({newer} newer without a verdict)" if newer else ""
    if kind == "green":
        return False, f"run {latest['id']} is green{past}"
    if kind == "broken":
        return True, f"run {latest['id']} broke outside the tests: {', '.join(blamed)}{past}"
    if len(judged) > 1 and judged[1][1] != "green":
        return True, f"runs {judged[1][0]['id']} and {latest['id']} were both red"
    return False, f"run {latest['id']} is red; one red run does not open the breaker"


def read(repo: str) -> tuple[bool, str]:
    return state(fetch_runs(repo), lambda run_id: fetch_jobs(repo, run_id))


def admits(is_open: bool, labels: list[str], head: str, fork: bool) -> bool:
    """May a PR with these labels and this branch pass the gate? A new PR's label can arrive
    after the event that started the gate, and labels start no run, so a branch of this
    repository named as a fix counts as well. A fork names its branches as it likes, and only
    the owner can label its PR."""
    return not is_open or FIX in labels or (head.startswith(PREFIX) and not fork)


def promotion() -> None:
    """For the promote job. It never fails the job for a run that may not promote: that is
    no failure of the promotion, and the job's other steps look at the output. A job that
    just ended can still read as running for a moment, so a no is asked again."""
    repo, run_id = os.environ["REPO"], os.environ["RUN_ID"]
    attempt = int(os.environ.get("RUN_ATTEMPT") or 1)
    for tried in range(1, TRIES + 1):
        allowed, why = may_promote(fetch_jobs(repo, run_id), attempt)
        if allowed or tried == TRIES:
            break
        time.sleep(WAIT)
    print(f"{'promote' if allowed else 'do not promote'}: {why}")
    for name in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY"):
        path = os.environ.get(name)
        if path:
            with open(path, "a", encoding="utf-8") as file:
                line = (
                    f"promote={'true' if allowed else 'false'}" if name == "GITHUB_OUTPUT" else why
                )
                file.write(line + "\n")


def main() -> None:
    if sys.argv[1:] == ["--may-promote"]:
        promotion()
        return
    is_open, why = read(os.environ["REPO"])
    print(f"{'open' if is_open else 'closed'}: {why}")
    if "PR_HEAD" in os.environ:
        labels = json.loads(os.environ.get("PR_LABELS") or "[]")
        fork = os.environ.get("PR_FORK") != "false"  # anything but a plain no is a fork
        if not admits(is_open, labels, os.environ["PR_HEAD"], fork):
            sys.exit(
                f"The circuit breaker on {BRANCH} is open ({why}). Only a fix merges now: "
                f"see the open integration-red issue and scripts/claim_fix.py."
            )
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as file:
            file.write(f"open={'true' if is_open else 'false'}\n")


if __name__ == "__main__":
    main()
