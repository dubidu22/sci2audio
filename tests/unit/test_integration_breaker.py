"""The circuit breaker on `integration` (docs/adr/0001): open after a run that broke outside the
tests or after two red runs, closed by the next green one, and read from the finished runs alone,
so a cancelled run, a PR run or a run on another branch never opens or closes it."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BREAKER = load(".github/scripts/breaker.py", "sci2audio_breaker")


def run(number: int, conclusion: str, **changes: object) -> dict[str, object]:
    """A finished run on integration; a higher number is a later run."""
    return {
        "id": number,
        "head_branch": "integration",
        "event": "push",
        "status": "completed",
        "conclusion": conclusion,
        "created_at": f"2026-12-01T10:{number:02d}:00Z",
    } | changes


def job(name: str, conclusion: str = "failure") -> dict[str, object]:
    return {"name": name, "status": "completed", "conclusion": conclusion}


TEST_FAILURE = [job("tests (ubuntu-latest, 1/3)"), job("lint and layers", "success")]
BROKEN_BUILD = [job("lint and layers"), job("tests (ubuntu-latest, 1/3)", "success")]


def state(runs: list[dict[str, object]], jobs: list[dict[str, object]] = TEST_FAILURE):
    return BREAKER.state(runs, lambda _run_id: jobs)


def test_no_run_yet_leaves_the_breaker_closed() -> None:
    assert state([])[0] is False


def test_a_green_latest_run_closes_the_breaker_whatever_came_before() -> None:
    runs = [run(3, "success"), run(2, "failure"), run(1, "failure")]
    assert state(runs, BROKEN_BUILD)[0] is False


def test_one_red_run_with_failing_tests_only_leaves_the_breaker_closed() -> None:
    assert state([run(2, "failure"), run(1, "success")])[0] is False


def test_two_red_runs_in_a_row_open_the_breaker() -> None:
    is_open, why = state([run(2, "failure"), run(1, "failure")])
    assert is_open is True
    assert "1 and 2" in why


def test_a_run_that_broke_outside_the_tests_opens_the_breaker_at_once() -> None:
    is_open, why = state([run(2, "failure"), run(1, "success")], BROKEN_BUILD)
    assert is_open is True
    assert "lint and layers" in why


def test_the_jobs_that_only_follow_the_others_never_count_as_a_broken_build() -> None:
    """ "CI passed" fails whenever a test fails; alone it must not read as a broken build."""
    jobs = [*TEST_FAILURE, job("CI passed"), job("report"), job("promote")]
    assert state([run(2, "failure"), run(1, "success")], jobs)[0] is False


def test_a_run_where_only_report_or_promote_failed_counts_as_green() -> None:
    """A GitHub API blip in `report` or a promotion that needs a look says nothing about the
    code: two such runs in a row leave the breaker closed."""
    after = [job("tests (ubuntu-latest, 1/3)", "success"), job("report"), job("promote")]
    assert state([run(2, "failure"), run(1, "failure")], after)[0] is False


def test_a_failed_promotion_before_one_red_run_is_not_a_second_red_run() -> None:
    jobs = {2: TEST_FAILURE, 1: [job("promote")]}
    runs = [run(2, "failure"), run(1, "failure")]
    assert BREAKER.state(runs, lambda run_id: jobs[run_id])[0] is False


def test_a_broken_build_before_a_run_with_failing_tests_keeps_the_breaker_open() -> None:
    jobs = {2: TEST_FAILURE, 1: BROKEN_BUILD}
    runs = [run(2, "failure"), run(1, "failure")]
    assert BREAKER.state(runs, lambda run_id: jobs[run_id])[0] is True


def test_a_red_run_that_started_no_job_is_a_broken_build() -> None:
    """A workflow file GitHub cannot read ends as a failure with no job."""
    is_open, why = state([run(2, "startup_failure"), run(1, "success")], [])
    assert is_open is True
    assert "no job started" in why


def test_a_cancelled_test_job_makes_a_run_red() -> None:
    """A leg that never got a runner ends `cancelled` while the run ends `failure`: nothing
    was tested there, so two such runs open the breaker."""
    jobs = [job("tests (macos-latest)", "cancelled"), job("lint and layers", "success")]
    assert state([run(2, "failure"), run(1, "failure")], jobs)[0] is True
    assert state([run(2, "failure"), run(1, "success")], jobs)[0] is False


NO_RUNNER = {
    "name": "full run / tests (macos-latest)",
    "status": "completed",
    "conclusion": "cancelled",
    "runner_id": 0,
    "runner_name": "",
    "steps": [],
}  # as GitHub listed it in the rehearsal (#1439)


def test_a_job_that_never_got_a_runner_is_no_failure() -> None:
    jobs = [NO_RUNNER, job("full run / lint and layers", "success"), job("full run / CI passed")]
    assert BREAKER.failed_jobs(jobs) == []
    assert BREAKER.without_runner(jobs) == ["tests (macos-latest)"]


def test_a_job_cancelled_while_it_ran_is_a_failure() -> None:
    ran = NO_RUNNER | {"runner_id": 1000036346, "steps": [{"name": "Set up job"}]}
    assert BREAKER.failed_jobs([ran]) == ["tests (macos-latest)"]
    assert BREAKER.without_runner([ran]) == []


WINDOWS_NO_RUNNER = NO_RUNNER | {"name": "full run / tests (windows-latest)"}
ALL_PASSED = [job("full run / lint and layers", "success"), job("full run / CI passed")]


def test_runs_that_only_lacked_a_runner_never_open_the_breaker() -> None:
    """Two runner outages in a row would otherwise close integration with nothing to fix."""
    only = [WINDOWS_NO_RUNNER, job("full run / CI passed")]
    assert state([run(3, "failure"), run(2, "failure"), run(1, "success")], only)[0] is False


def test_a_run_that_lacked_only_the_macos_runner_is_green() -> None:
    """Decided on 30 Nov 2026: macOS runners were missing in most full runs that day, and
    main stood still. Without that one leg the run still moves main and closes the breaker."""
    jobs = [NO_RUNNER, *ALL_PASSED]
    assert BREAKER.verdict(run(2, "failure"), lambda _id: jobs) == ("green", [])
    is_open, why = state([run(2, "failure"), run(1, "failure")], jobs)
    assert (is_open, why) == (False, "run 2 is green")


def full_run(**changes: dict[str, object] | None) -> list[dict[str, object]]:
    """The jobs of a green full run as GitHub lists them; `changes` replaces a job by its own
    name, or drops it with None."""
    names = [*BREAKER.MUST_RUN, "tests (macos-latest)", "web paths", "CI passed"]
    jobs = {
        name: job(f"full run / {name}", "success") | {"runner_id": 7, "steps": [{}]}
        for name in names
    }
    jobs["reported"] = job("full run / browser (Linux, x, 1/2, reported only)", "skipped")
    for name, change in changes.items():
        if change is None:
            del jobs[name]
        else:
            jobs[name] = jobs[name] | change
    return [*jobs.values(), job("report", None) | {"status": "in_progress"}]


MACOS = "tests (macos-latest)"
NO_MACOS_RUNNER = {MACOS: NO_RUNNER, "CI passed": {"conclusion": "failure"}}


def test_a_full_run_may_promote_when_every_job_passed() -> None:
    assert BREAKER.may_promote(full_run()) == (True, "every job passed")


def test_a_full_run_may_promote_without_the_macos_leg_when_it_got_no_runner() -> None:
    allowed, why = BREAKER.may_promote(full_run(**NO_MACOS_RUNNER))
    assert allowed is True
    assert "tests (macos-latest), which got no runner" in why


@pytest.mark.parametrize(
    "jobs",
    [
        [],
        [job("full run / CI passed", "failure"), job("report"), job("promote")],
        [NO_RUNNER, job("full run / CI passed", "failure")],
    ],
)
def test_a_run_whose_jobs_are_not_all_listed_never_promotes(jobs: list[dict[str, object]]) -> None:
    """The barrier in front of main says yes only to what it can see whole: an empty or short
    answer of the API is not a run in which every job passed."""
    assert BREAKER.may_promote(jobs)[0] is False


def test_ci_passed_must_have_finished_and_be_listed() -> None:
    assert BREAKER.may_promote(full_run(**{"CI passed": None}))[0] is False
    running = {"status": "in_progress", "conclusion": None}
    assert BREAKER.may_promote(full_run(**{"CI passed": running}))[0] is False


def test_without_the_macos_exception_the_answer_is_ci_passeds() -> None:
    assert BREAKER.may_promote(full_run(**{"CI passed": {"conclusion": "failure"}}))[0] is False


@pytest.mark.parametrize(
    "name", ["tests (windows-latest)", "tests (ubuntu-latest, 2/3)", "licences"]
)
def test_a_missing_leg_stops_a_promotion_without_macos(name: str) -> None:
    allowed, why = BREAKER.may_promote(full_run(**NO_MACOS_RUNNER, **{name: None}))
    assert allowed is False
    assert name in why


@pytest.mark.parametrize(
    "state_of",
    [
        {"conclusion": "failure"},
        {"conclusion": "skipped"},
        {"conclusion": "neutral"},
        {"conclusion": "cancelled"},
        {"status": "in_progress", "conclusion": None},
    ],
)
def test_without_macos_every_other_job_must_have_succeeded(state_of: dict[str, object]) -> None:
    jobs = full_run(**NO_MACOS_RUNNER, **{"tests (windows-latest)": state_of})
    allowed, why = BREAKER.may_promote(jobs)
    assert allowed is False
    assert "tests (windows-latest)" in why


def test_no_other_job_may_be_missing_a_runner_for_a_promotion() -> None:
    windows = NO_RUNNER | {"name": "full run / tests (windows-latest)"}
    jobs = full_run(**{"tests (windows-latest)": windows, "CI passed": {"conclusion": "failure"}})
    assert BREAKER.may_promote(jobs)[0] is False


def test_a_macos_leg_that_ran_and_failed_or_was_cancelled_stops_the_promotion() -> None:
    for conclusion in ("failure", "cancelled"):
        jobs = full_run(
            **{MACOS: {"conclusion": conclusion}, "CI passed": {"conclusion": "failure"}}
        )
        assert BREAKER.may_promote(jobs)[0] is False


def test_a_rerun_never_promotes_without_macos() -> None:
    """A leg a person cancelled while it waited looks like one without a runner; rerunning
    the promote job alone would then promote a cancelled run."""
    jobs = full_run(**NO_MACOS_RUNNER)
    assert BREAKER.may_promote(jobs, attempt=1)[0] is True
    allowed, why = BREAKER.may_promote(jobs, attempt=2)
    assert allowed is False
    assert "rerun" in why
    assert BREAKER.may_promote(full_run(), attempt=2)[0] is True


def test_the_promote_job_is_told_through_its_output_and_never_fails_on_a_no(
    monkeypatch, tmp_path, capsys
) -> None:
    output = tmp_path / "output"
    monkeypatch.setenv("REPO", "o/r")
    monkeypatch.setenv("RUN_ID", "9")
    monkeypatch.setenv("RUN_ATTEMPT", "1")
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(sys, "argv", ["breaker.py", "--may-promote"])
    answers = [
        full_run(
            **{
                "tests (windows-latest)": {"conclusion": "failure"},
                "CI passed": {"conclusion": "failure"},
            }
        )
    ]
    reads: list[int] = []

    def fetch(_repo: str, _run: str) -> list[dict[str, object]]:
        reads.append(1)
        return answers[0]

    monkeypatch.setattr(BREAKER, "fetch_jobs", fetch)
    monkeypatch.setattr(BREAKER.time, "sleep", lambda _seconds: None)
    BREAKER.main()
    assert output.read_text(encoding="utf-8") == "promote=false\n"
    assert capsys.readouterr().out.startswith("do not promote: ")
    assert len(reads) == BREAKER.TRIES  # a no is asked again: a job may still read as running
    answers[0] = full_run(**NO_MACOS_RUNNER)
    BREAKER.main()
    assert output.read_text(encoding="utf-8").endswith("promote=true\n")
    monkeypatch.setenv("RUN_ATTEMPT", "2")
    BREAKER.main()
    assert output.read_text(encoding="utf-8").endswith("promote=false\n")


def test_a_run_that_lacked_a_runner_is_looked_past_for_the_two_red_runs() -> None:
    jobs = {3: [WINDOWS_NO_RUNNER], 2: TEST_FAILURE, 1: TEST_FAILURE}
    runs = [run(3, "failure"), run(2, "failure"), run(1, "failure")]
    is_open, why = BREAKER.state(runs, lambda run_id: jobs[run_id])
    assert is_open is True
    assert "1 and 2" in why


def test_a_missing_runner_beside_a_failing_test_is_a_red_run() -> None:
    jobs = [NO_RUNNER, *TEST_FAILURE]
    assert state([run(2, "failure"), run(1, "failure")], jobs)[0] is True


def test_a_broken_build_stays_open_behind_runs_without_a_verdict() -> None:
    jobs = {3: [WINDOWS_NO_RUNNER], 2: [WINDOWS_NO_RUNNER], 1: BROKEN_BUILD}
    runs = [run(3, "failure"), run(2, "failure"), run(1, "failure")]
    is_open, why = BREAKER.state(runs, lambda run_id: jobs[run_id])
    assert is_open is True
    assert "2 newer without a verdict" in why


@pytest.mark.parametrize(
    "unsure",
    [
        {"runner_id": None, "steps": None},
        {"runner_id": 0},  # no list of steps given
        {"runner_id": 0, "steps": [], "conclusion": "failure"},
    ],
)
def test_a_job_that_only_looks_a_little_like_one_without_a_runner_is_a_failure(
    unsure: dict[str, object],
) -> None:
    """When in doubt the job failed: the safe side."""
    job_read = {"name": "tests (macos-latest)", "status": "completed", "conclusion": "cancelled"}
    assert BREAKER.failed_jobs([job_read | unsure]) == ["tests (macos-latest)"]


def test_an_answer_github_would_repeat_is_not_asked_for_again() -> None:
    call, waits = reads((1, "", "gh: Not Found (HTTP 404)"))
    with pytest.raises(SystemExit, match="HTTP 404"):
        BREAKER.gh_api("repos/o/r", call=call, wait=waits.append)
    assert waits == []


def test_only_runs_without_a_verdict_leave_the_breaker_closed() -> None:
    is_open, why = state([run(1, "failure")], [WINDOWS_NO_RUNNER])
    assert is_open is False
    assert "says anything" in why


def test_a_cancelled_job_outside_the_tests_is_a_broken_build() -> None:
    assert state([run(1, "failure")], [job("types (pyright)", "cancelled")])[0] is True


def test_a_skipped_job_is_not_a_failure() -> None:
    jobs = [job("web paths", "skipped"), *TEST_FAILURE]
    assert state([run(2, "failure"), run(1, "success")], jobs)[0] is False


def test_jobs_of_the_called_ci_workflow_are_known_by_their_own_names() -> None:
    """GitHub lists them as "full run / job"; the caller itself only repeats their result."""
    jobs = [
        job("full run / tests (ubuntu-latest, 1/3)"),
        job("full run / CI passed"),
        job("full run"),
        job("report"),
    ]
    assert BREAKER.failed_jobs(jobs) == ["tests (ubuntu-latest, 1/3)"]
    assert state([run(2, "failure"), run(1, "success")], jobs)[0] is False
    broken = [job("full run / lint and layers"), job("full run")]
    assert state([run(1, "failure")], broken) == (
        True,
        "run 1 broke outside the tests: lint and layers",
    )


def test_the_gate_admits_every_pr_while_the_breaker_is_closed() -> None:
    assert BREAKER.admits(False, [], "issue-7-something", fork=False) is True
    assert BREAKER.admits(False, [], "issue-7-something", fork=True) is True


def test_the_gate_admits_only_a_fix_while_the_breaker_is_open() -> None:
    assert BREAKER.admits(True, ["chore"], "issue-7-something", fork=False) is False
    assert BREAKER.admits(True, ["integration-fix"], "issue-7-something", fork=False) is True


def test_a_fix_whose_label_has_not_arrived_is_known_by_its_branch() -> None:
    assert BREAKER.admits(True, [], "integration-fix/41", fork=False) is True
    assert BREAKER.admits(True, [], "my-integration-fix/41", fork=False) is False


def test_a_fork_cannot_name_its_branch_into_a_fix() -> None:
    """Its branch name is its own choice; only the owner can label its PR."""
    assert BREAKER.admits(True, [], "integration-fix/41", fork=True) is False
    assert BREAKER.admits(True, ["integration-fix"], "anything", fork=True) is True


def gate(monkeypatch, is_open: bool, **env: str) -> None:
    """The script as the gate runs it, the breaker's state given."""
    monkeypatch.setattr(BREAKER, "read", lambda _repo: (is_open, "runs 1 and 2 were both red"))
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.setenv("REPO", "o/r")
    for name in ("PR_HEAD", "PR_LABELS", "PR_FORK"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    BREAKER.main()


def test_in_the_gate_an_open_breaker_fails_an_ordinary_pr(monkeypatch, capsys) -> None:
    with pytest.raises(SystemExit) as stopped:
        gate(monkeypatch, True, PR_HEAD="issue-7-x", PR_LABELS='["chore"]', PR_FORK="false")
    assert "runs 1 and 2 were both red" in str(stopped.value)
    assert capsys.readouterr().out.startswith("open: ")


def test_in_the_gate_a_fix_passes_an_open_breaker(monkeypatch) -> None:
    gate(monkeypatch, True, PR_HEAD="x", PR_LABELS='["integration-fix"]', PR_FORK="false")
    gate(monkeypatch, True, PR_HEAD="integration-fix/41", PR_LABELS="[]", PR_FORK="false")


def test_in_the_gate_a_pr_whose_origin_is_not_stated_counts_as_a_fork(monkeypatch) -> None:
    with pytest.raises(SystemExit):
        gate(monkeypatch, True, PR_HEAD="integration-fix/41", PR_LABELS="[]")
    with pytest.raises(SystemExit):
        gate(monkeypatch, True, PR_HEAD="integration-fix/41", PR_LABELS="", PR_FORK="true")


def test_outside_the_gate_the_script_only_says_the_state(monkeypatch, capsys) -> None:
    gate(monkeypatch, True)
    assert capsys.readouterr().out.startswith("open: ")


def reads(*answers: tuple[int, str, str]):
    """gh, answering in turn; and the waits between the tries."""
    left = list(answers)
    waits: list[float] = []
    return (lambda *_args: left.pop(0)), waits


def test_a_read_that_fails_once_is_tried_again() -> None:
    """Found in the rehearsal (#1439): one dropped connection must not fail a PR's gate."""
    call, waits = reads((1, "", "read tcp: connection reset"), (0, "{}", ""))
    assert BREAKER.gh_api("repos/o/r", call=call, wait=waits.append) == "{}"
    assert waits == [BREAKER.WAIT]


def test_a_read_that_keeps_failing_ends_with_what_github_said() -> None:
    call, waits = reads(*[(1, "", "HTTP 502")] * BREAKER.TRIES)
    with pytest.raises(SystemExit, match="HTTP 502"):
        BREAKER.gh_api("repos/o/r", call=call, wait=waits.append)
    assert len(waits) == BREAKER.TRIES - 1


def test_a_timed_out_job_outside_the_tests_is_a_broken_build() -> None:
    jobs = [job("types (pyright)", "timed_out")]
    assert state([run(1, "failure")], jobs)[0] is True


def test_a_cancelled_run_between_two_red_ones_is_skipped() -> None:
    runs = [run(3, "failure"), run(2, "cancelled"), run(1, "failure")]
    assert state(runs)[0] is True


def test_a_cancelled_latest_run_does_not_hide_the_green_one_before_it() -> None:
    assert state([run(2, "cancelled"), run(1, "success")], BROKEN_BUILD)[0] is False


def test_runs_of_other_branches_events_and_unfinished_runs_are_not_counted() -> None:
    runs = [
        run(5, "failure", head_branch="main"),
        run(4, "failure", event="pull_request"),
        run(3, None, status="in_progress"),
        run(2, "failure"),
        run(1, "success"),
    ]
    assert [r["id"] for r in BREAKER.counted(runs)] == [2, 1]
    assert state(runs)[0] is False


def test_a_run_started_by_hand_counts() -> None:
    runs = [run(2, "failure", event="workflow_dispatch"), run(1, "failure")]
    assert state(runs)[0] is True


def test_the_runs_are_read_newest_first_whatever_order_they_arrive_in() -> None:
    assert state([run(1, "failure"), run(2, "failure"), run(3, "success")])[0] is False


def test_the_jobs_are_only_asked_for_when_the_latest_run_is_red() -> None:
    def never(_run_id: object) -> list[dict[str, object]]:
        raise AssertionError("no jobs needed for a green run")

    assert BREAKER.state([run(1, "success")], never)[0] is False
