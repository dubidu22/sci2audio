"""The report on a full run on `integration` (docs/adr/0001): a test that passed on its rerun is
a flake and never a failure, a failure has one issue however often and wherever it recurs, an
outage has one umbrella issue, and a green run closes the issues and the fix PRs left open."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # a dataclass looks its module up there
    spec.loader.exec_module(module)
    return module


REPORT = load(".github/scripts/integration_report.py", "sci2audio_integration_report")

SAMPLE = """\
from pathlib import Path

import pytest

SEEN = Path(__file__).with_name("seen")


def test_passes():
    pass


def test_fails_once_then_passes():
    if not SEEN.exists():
        SEEN.write_text("1")
        pytest.fail("first try")


@pytest.mark.parametrize("n", [1])
def test_always_fails(n):
    assert n == 2
"""


@pytest.fixture(scope="module")
def junit(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The JUnit file of a real run with one rerun, written by the installed pytest and
    pytest-rerunfailures, so the reader is tested against what the plugin really writes."""
    folder = tmp_path_factory.mktemp("rerun")
    (folder / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")  # not the repo's settings
    (folder / "test_sample.py").write_text(SAMPLE, encoding="utf-8")
    ran = subprocess.run(  # our own interpreter on the three tests above
        [sys.executable, "-m", "pytest", "--reruns", "1", "--junitxml=leg.xml", "-q"],
        cwd=folder,
        capture_output=True,
        text=True,
        check=False,
    )
    assert "1 failed, 2 passed, 2 rerun" in ran.stdout, ran.stdout + ran.stderr
    return folder / "leg.xml"


def test_a_test_that_passed_on_its_rerun_is_a_flake_and_not_a_failure(junit: Path) -> None:
    failed, flaky, red_legs = REPORT.read_junit([junit])
    assert red_legs == {"pytest"}
    assert failed == {"test_sample::test_always_fails[1]"}
    assert flaky == {"test_sample::test_fails_once_then_passes"}


def case(name: str, failure: bool = False) -> str:
    inner = '<failure message="no">trace</failure>' if failure else ""
    return f'<testcase classname="tests.unit.test_a" name="{name}">{inner}</testcase>'


def leg(tmp_path: Path, name: str, *cases: str) -> Path:
    file = tmp_path / f"{name}.xml"
    suite = f'<testsuite name="{name}">{"".join(cases)}</testsuite>'
    file.write_text(f"<testsuites>{suite}</testsuites>", "utf-8")
    return file


def test_a_test_that_ran_once_on_each_of_three_systems_is_not_a_flake(tmp_path: Path) -> None:
    files = [leg(tmp_path, system, case("test_x")) for system in ("linux", "macos", "windows")]
    assert REPORT.read_junit(files) == (set(), set(), set())


def test_a_test_that_fails_on_one_system_and_flakes_on_another_is_a_failure(tmp_path: Path) -> None:
    files = [
        leg(tmp_path, "linux", case("test_x"), case("test_x")),
        leg(tmp_path, "windows", case("test_x"), case("test_x", failure=True)),
    ]
    assert REPORT.read_junit(files) == ({"tests.unit.test_a::test_x"}, set(), {"windows"})


def test_an_error_in_a_fixture_counts_as_a_failure(tmp_path: Path) -> None:
    broken = '<testcase classname="tests.unit.test_a" name="test_x"><error>setup</error></testcase>'
    assert REPORT.read_junit([leg(tmp_path, "linux", broken)])[0] == {"tests.unit.test_a::test_x"}


def plan(**changes: object) -> list:
    given: dict[str, object] = {
        "failed": set(),
        "flaky": set(),
        "failed_jobs": [],
        "red_legs": None,
        "no_runner": [],
        "issues": [],
        "fix_prs": [],
        "window": ["abc1234 textprep: a change (#7)", "def5678 web: another (#8)"],
        "sha": "f" * 40,
        "run_url": "https://example.test/run/1",
    }
    given |= changes
    if given["red_legs"] is None:  # by default every failed job named its failing tests
        named = set(given["failed_jobs"]) if given["failed"] else set()  # type: ignore[call-overload]
        given["red_legs"] = named
    return REPORT.plan(**given)


TEST = "tests.unit.test_a::test_x"
TESTS_JOB = ["tests (ubuntu-latest, 1/3)"]


def issue(number: int, body: str, label: str = "integration-red") -> dict[str, object]:
    return {"number": number, "body": body, "labels": [label]}


def test_a_failing_test_opens_one_issue_with_the_suspect_window() -> None:
    (action,) = plan(failed={TEST}, failed_jobs=TESTS_JOB)
    assert action.kind == "create"
    assert action.labels == ("integration-red", "ready-for-agent")
    assert TEST in action.title
    assert REPORT.mark(TEST) in action.body
    assert "abc1234 textprep: a change (#7)" in action.body
    assert "def5678 web: another (#8)" in action.body
    assert "f" * 40 in action.body


def test_a_failure_that_recurs_gets_a_comment_on_its_issue_and_no_twin() -> None:
    (first,) = plan(failed={TEST}, failed_jobs=TESTS_JOB)
    (again,) = plan(failed={TEST}, failed_jobs=TESTS_JOB, issues=[issue(41, first.body)])
    assert (again.kind, again.number) == ("comment", 41)


def test_two_failing_tests_get_an_issue_each() -> None:
    other = "tests.unit.test_b::test_y"
    actions = plan(
        failed={TEST, other}, failed_jobs=TESTS_JOB, issues=[issue(41, REPORT.mark(TEST))]
    )
    assert sorted((a.kind, a.number) for a in actions) == [("comment", 41), ("create", None)]


def test_a_test_id_with_any_character_still_finds_its_issue() -> None:
    odd = "tests.unit.test_a::test_x[--> <!-- ]"
    (first,) = plan(failed={odd}, failed_jobs=TESTS_JOB)
    (again,) = plan(failed={odd}, failed_jobs=TESTS_JOB, issues=[issue(5, first.body)])
    assert again.kind == "comment"
    assert "-->" not in REPORT.mark(odd).removesuffix("-->")


def test_more_failing_tests_than_the_limit_are_one_umbrella_issue() -> None:
    failed = {f"tests.unit.test_a::test_{n}" for n in range(REPORT.MANY + 1)}
    (action,) = plan(failed=failed, failed_jobs=TESTS_JOB)
    assert action.kind == "create"
    assert REPORT.mark(REPORT.UMBRELLA) in action.body
    assert all(test in action.body for test in failed)
    assert len(plan(failed=set(sorted(failed)[:-1]), failed_jobs=TESTS_JOB)) == REPORT.MANY


def test_a_job_failing_outside_the_tests_is_one_umbrella_issue() -> None:
    (action,) = plan(failed={TEST}, failed_jobs=["lint and layers", *TESTS_JOB])
    assert REPORT.mark(REPORT.UMBRELLA) in action.body
    assert "lint and layers" in action.body


def test_a_test_job_that_failed_without_naming_a_test_is_one_umbrella_issue() -> None:
    """A crashed or timed-out job writes no failure; the run is red all the same."""
    (action,) = plan(failed_jobs=TESTS_JOB)
    assert action.kind == "create"
    assert REPORT.mark(REPORT.UMBRELLA) in action.body


def test_a_leg_that_crashed_beside_a_leg_with_a_failing_test_is_an_umbrella_issue() -> None:
    """Two test jobs failed but only one JUnit file names a failure: the other leg died before
    pytest could say why (setup, import, collection, a timeout); a test issue would hide it."""
    jobs = ["tests (ubuntu-latest, 1/3)", "tests (windows-latest)"]
    (action,) = plan(failed={TEST}, failed_jobs=jobs, red_legs={jobs[0]})
    assert REPORT.mark(REPORT.UMBRELLA) in action.body
    assert "failed without naming a test:\n\n- `tests (windows-latest)`" in action.body
    assert TEST in action.body


def test_one_leg_with_two_failing_tests_does_not_hide_a_leg_that_crashed() -> None:
    """Counting failures would call this even; the legs are matched by name."""
    jobs = ["tests (ubuntu-latest, 1/3)", "tests (windows-latest)"]
    failed = {TEST, "tests.unit.test_b::test_y"}
    (action,) = plan(failed=failed, failed_jobs=jobs, red_legs={jobs[0]})
    assert REPORT.mark(REPORT.UMBRELLA) in action.body


def test_a_cancelled_or_unfinished_job_is_never_a_green_run() -> None:
    """A macOS leg that got no runner ends `cancelled`: the run closes no issue and no fix PR."""
    jobs = [
        {"name": "tests (macos-latest)", "status": "completed", "conclusion": "cancelled"},
        {"name": "tests (windows-latest)", "status": "in_progress", "conclusion": None},
        {"name": "lint and layers", "status": "completed", "conclusion": "success"},
        {"name": "report", "status": "in_progress", "conclusion": None},
        {"name": "promote", "status": "queued", "conclusion": None},
    ]
    not_passed = REPORT.breaker.failed_jobs(jobs)
    assert not_passed == ["tests (macos-latest)", "tests (windows-latest)"]
    actions = plan(failed_jobs=not_passed, issues=[issue(9, "other")], fix_prs=[50])
    assert [a.kind for a in actions] == ["create"]
    assert REPORT.mark(REPORT.UMBRELLA) in actions[0].body


MAC = "tests (macos-latest)"
WINDOWS = "tests (windows-latest)"


def test_a_job_that_got_no_runner_asks_the_owner_and_blames_no_commit() -> None:
    """Seen in three runs of the rehearsal (#1439): nothing in the code failed, so no fix agent is
    sent to bisect and nothing is closed as if the run were green."""
    open_ones = [issue(41, REPORT.mark(TEST))]
    (action,) = plan(no_runner=[WINDOWS], issues=open_ones, fix_prs=[50])
    assert (action.kind, action.labels) == ("create", ("ready-for-human",))
    assert REPORT.NO_RUNNER_MARK in action.body
    assert WINDOWS in action.body
    assert "Suspect window" not in action.body
    assert "abc1234" not in action.body
    assert "Nothing in the code failed" in action.body


def test_a_run_that_lacked_only_the_macos_runner_is_green_and_says_main_moves_without_it() -> None:
    """Decided on 30 Nov 2026: main then moves on Linux and Windows. The red issues and fix
    PRs close as after any green run; the owner's issue says what was not tested."""
    open_ones = [issue(41, REPORT.mark(TEST))]
    actions = plan(no_runner=[MAC], issues=open_ones, fix_prs=[50])
    assert [(a.kind, a.number) for a in actions] == [
        ("close", 41),
        ("close_pr", 50),
        ("create", None),
    ]
    owner = actions[-1]
    assert owner.labels == ("ready-for-human",)
    assert "`main` moves without it" in owner.body
    assert "did not move" not in owner.body


def test_the_owners_issue_stays_open_until_a_run_had_every_runner() -> None:
    (first,) = plan(no_runner=[MAC])
    waiting = [issue(60, first.body, label="ready-for-human")]
    (again,) = plan(no_runner=[MAC], issues=waiting)
    assert (again.kind, again.number) == ("comment", 60)
    (done,) = plan(issues=waiting)
    assert (done.kind, done.number) == ("close", 60)


def test_a_second_run_without_a_runner_comments_on_the_one_issue() -> None:
    (first,) = plan(no_runner=[WINDOWS])
    waiting = [issue(60, first.body, label="ready-for-human")]
    (again,) = plan(no_runner=[WINDOWS], issues=waiting)
    assert (again.kind, again.number) == ("comment", 60)


def test_a_failing_test_beside_a_job_without_a_runner_gets_its_own_issue() -> None:
    """The missing runner is not a leg that failed without naming a test: no umbrella."""
    actions = plan(failed={TEST}, failed_jobs=TESTS_JOB, no_runner=[WINDOWS])
    assert [(a.kind, a.labels) for a in actions] == [
        ("create", ("integration-red", "ready-for-agent")),
        ("create", ("ready-for-human",)),
    ]
    assert REPORT.mark(TEST) in actions[0].body
    # the owner is not told that nothing failed when something did
    assert "Nothing in the code failed" not in actions[1].body
    assert "counts as red" in actions[1].body


def test_a_green_run_closes_every_no_runner_issue() -> None:
    (first,) = plan(no_runner=[MAC])
    waiting = [issue(n, first.body, label="ready-for-human") for n in (60, 61)]
    assert [(a.kind, a.number) for a in plan(issues=waiting)] == [("close", 60), ("close", 61)]


def test_another_issue_for_the_owner_is_left_alone_by_a_green_run() -> None:
    assert plan(issues=[issue(7, REPORT.PROMOTION_MARK, label="ready-for-human")]) == []


def test_the_jobs_are_read_again_until_they_have_finished() -> None:
    running = {"name": "tests (windows-latest)", "status": "in_progress", "conclusion": None}
    done = running | {"status": "completed", "conclusion": "failure"}
    report = {"name": "report", "status": "in_progress", "conclusion": None}
    answers = [[running, report], [done, report]]
    waits: list[float] = []
    jobs = REPORT.settled_jobs("o/r", "1", lambda _repo, _run: answers.pop(0), waits.append)
    assert jobs == [done, report]
    assert waits == [REPORT.WAIT]


def test_a_huge_outage_still_fits_a_github_issue_and_keeps_the_suspect_window() -> None:
    failed = {f"tests.unit.test_a::test_{n:05d}[{'x' * 80}]" for n in range(2000)}
    (action,) = plan(failed=failed, failed_jobs=TESTS_JOB)
    assert len(action.body) < 65_536
    assert "abc1234 textprep: a change (#7)" in action.body
    assert "scripts/claim_fix.py" in action.body


def test_a_very_long_test_id_still_fits_a_github_title() -> None:
    long = "tests.unit.test_a::test_x[" + "y" * 400 + "]"
    (action,) = plan(failed={long}, failed_jobs=TESTS_JOB)
    assert len(action.title) <= 256
    assert REPORT.mark(long) in action.body


def test_two_legs_that_both_name_their_failing_test_get_a_test_issue() -> None:
    jobs = ["tests (ubuntu-latest, 1/3)", "tests (windows-latest)"]
    (action,) = plan(failed={TEST}, failed_jobs=jobs, red_legs=set(jobs))
    assert REPORT.mark(TEST) in action.body


def test_a_test_listed_twice_in_one_leg_whose_last_try_failed_is_no_flake(tmp_path: Path) -> None:
    file = leg(tmp_path, "linux", case("test_x"), case("test_x", failure=True))
    assert REPORT.read_junit([file]) == ({"tests.unit.test_a::test_x"}, set(), {"linux"})


def test_a_recurring_outage_gets_a_comment_on_the_umbrella_issue() -> None:
    open_one = [issue(9, REPORT.mark(REPORT.UMBRELLA))]
    (action,) = plan(failed_jobs=["lint and layers"], issues=open_one)
    assert (action.kind, action.number) == ("comment", 9)


def test_a_green_run_closes_the_red_issues_and_the_open_fix_prs() -> None:
    issues = [
        issue(41, REPORT.mark(TEST)),
        issue(9, REPORT.mark(REPORT.UMBRELLA)),
        issue(3, REPORT.FLAKES_MARK, label="integration-flakes"),
    ]
    actions = plan(issues=issues, fix_prs=[52, 50])
    assert [(a.kind, a.number) for a in actions] == [
        ("close", 41),
        ("close", 9),
        ("close_pr", 50),
        ("close_pr", 52),
    ]
    assert all("f" * 40 in a.body for a in actions)


def test_a_red_run_closes_nothing() -> None:
    actions = plan(failed={TEST}, failed_jobs=TESTS_JOB, issues=[issue(9, "other")], fix_prs=[50])
    assert [a.kind for a in actions] == ["create"]


def test_flakes_go_to_one_standing_issue_on_a_green_and_on_a_red_run() -> None:
    (new,) = plan(flaky={TEST})
    assert (new.kind, new.labels) == ("create", ("integration-flakes",))
    assert REPORT.FLAKES_MARK in new.body
    assert TEST in new.body
    standing = [issue(3, new.body, label="integration-flakes")]
    red = plan(
        failed={"tests.unit.test_b::test_y"}, failed_jobs=TESTS_JOB, flaky={TEST}, issues=standing
    )
    assert [(a.kind, a.number) for a in red] == [("create", None), ("comment", 3)]
    assert TEST in red[1].body


def promotion(failed: bool, issues: list[dict[str, object]]) -> list:
    return REPORT.promotion_plan(
        issues, failed=failed, why="main is not an ancestor", sha="f" * 40, run_url="https://x/1"
    )


def test_a_failed_promotion_opens_one_issue_for_the_owner() -> None:
    (action,) = promotion(True, [issue(7, "something else", label="ready-for-human")])
    assert (action.kind, action.labels) == ("create", ("ready-for-human",))
    assert REPORT.PROMOTION_MARK in action.body
    assert "main is not an ancestor" in action.body
    assert "f" * 40 in action.body


def test_promotions_that_fail_again_comment_on_the_one_open_issue() -> None:
    (first,) = promotion(True, [])
    open_one = [issue(12, first.body, label="ready-for-human")]
    (again,) = promotion(True, open_one)
    assert (again.kind, again.number) == ("comment", 12)


def test_a_promotion_that_worked_closes_the_open_issue_and_writes_nothing_else() -> None:
    (first,) = promotion(True, [])
    (done,) = promotion(False, [issue(12, first.body, label="ready-for-human")])
    assert (done.kind, done.number) == ("close", 12)
    assert promotion(False, [issue(7, "something else", label="ready-for-human")]) == []


def test_the_promote_job_reads_the_owners_open_issues_and_writes_one_action(monkeypatch) -> None:
    calls: list[tuple[str, ...]] = []

    def gh(*args: str) -> str:
        calls.append(args)
        return "[]"

    monkeypatch.setattr(REPORT, "gh", gh)
    monkeypatch.setenv("REPO", "o/r")
    monkeypatch.setenv("SHA", "f" * 40)
    monkeypatch.setenv("RUN_URL", "https://x/1")
    monkeypatch.setenv("WHY", "main is not an ancestor")
    monkeypatch.setattr(sys, "argv", ["integration_report.py", "--promotion", "failed"])
    REPORT.main()
    listing, create = calls
    assert listing[:2] == ("issue", "list")
    assert listing[listing.index("--label") + 1] == "ready-for-human"
    assert create[:2] == ("issue", "create")
    assert "main is not an ancestor" in create[create.index("--body") + 1]


@pytest.mark.parametrize("words", [[], ["finished"], ["failed", "done"]])
def test_the_promote_job_must_say_failed_or_done(monkeypatch, words: list[str]) -> None:
    monkeypatch.setenv("REPO", "o/r")
    monkeypatch.setenv("SHA", "f" * 40)
    monkeypatch.setattr(sys, "argv", ["integration_report.py", "--promotion", *words])
    with pytest.raises(SystemExit, match=r"failed\|done"):
        REPORT.main()


def test_each_action_becomes_one_gh_call() -> None:
    calls: list[tuple[str, ...]] = []

    def record(*args: str) -> str:
        calls.append(args)
        return ""

    for action in (
        REPORT.Action("create", title="t", body="b", labels=("x", "y")),
        REPORT.Action("comment", 4, body="b"),
        REPORT.Action("close", 5, body="b"),
        REPORT.Action("close_pr", 6, body="b"),
    ):
        REPORT.apply(action, "o/r", record)
    assert calls == [
        (
            "issue",
            "create",
            "-R",
            "o/r",
            "--title",
            "t",
            "--body",
            "b",
            "--label",
            "x",
            "--label",
            "y",
        ),
        ("issue", "comment", "4", "-R", "o/r", "--body", "b"),
        ("issue", "close", "5", "-R", "o/r", "--comment", "b"),
        ("pr", "close", "6", "-R", "o/r", "--comment", "b"),
    ]


# ---- a promotion closes the issues its commits name (#1562) -----------------------------------


@pytest.mark.parametrize(
    ("message", "numbers"),
    [
        ("web: a title (#12) (#34)\n\nCloses #12", [12]),
        ("t\n\nCloses #3, #1 and #2.", [3, 1, 2]),
        ("t\n\nCloses #1, closes #2", [1, 2]),
        ("t\n\nCloses #1\nFixes #2\nresolved #3", [1, 2, 3]),
        ("t\n\nSome words first.\nFIXES: #7\nAnd words after.", [7]),
        ("t\n\nCloses #5\nCloses #5", [5]),
        ("t\n\nNo line at all, though it mentions #9.", []),
        ("", []),
    ],
)
def test_a_closing_line_names_one_or_several_issues(message: str, numbers: list[int]) -> None:
    assert REPORT.closing_numbers(message) == numbers


@pytest.mark.parametrize(
    "message",
    [
        "web: this fixes #12 for good",  # a sentence, not a line of its own
        "t\n\nThis closes #12.",
        "t\n\nCloses #12 partly",  # a line that says more than the link is a sentence
        "t\n\nCloses 12",
        "t\n\nCloses other/repo#12",
        "t\n\nCloses #12abc",
        "t\n\nEncloses #12",
        "t\n\n```\nCloses #12\n```",
        "t\n\n~~~text\nCloses #12\n~~~",
        "t\n\n    Closes #12",  # indented as code
        "t\n\n\tCloses #12",
        'Revert "web: a title (#30)"\n\n> web: a title (#30)\n>\n> Closes #12',
        'Revert "web: a title (#30)"\n\nThis reverts commit 0123abc.',
    ],
)
def test_a_closing_word_in_a_sentence_in_code_or_in_a_quote_closes_nothing(message: str) -> None:
    """The commit that undoes a change quotes it; closing the quoted issue again would hide
    that it is open once more. Missing a link costs a click, a wrong close hides work."""
    assert REPORT.closing_numbers(message) == []


def test_a_closing_line_after_a_code_block_counts_again() -> None:
    assert REPORT.closing_numbers("t\n\n```\nCloses #1\n```\nCloses #2") == [2]


def test_a_code_block_ends_only_at_its_own_marker() -> None:
    longer = "t\n\n````\n```\nCloses #1\n```\nCloses #2\n````\nCloses #3"
    assert REPORT.closing_numbers(longer) == [3]
    assert REPORT.closing_numbers("t\n\n```\n~~~\nCloses #1\n```\nCloses #2") == [2]


COMMITS = [
    ("aaaaaaa", "web: one (#1) (#10)", "Closes #1"),
    ("bbbbbbb", "web: two (#2) (#11)", "Closes #2\nCloses #3"),
    ("ccccccc", "web: more of one (#1) (#12)", "Closes #1"),
    ("ddddddd", "docs: nothing", ""),
]


def promoted(states: dict[int, str], fail: frozenset[int] = frozenset()):
    closed: list[tuple[int, str]] = []

    def look(number: int) -> str:
        if states[number] == "boom":
            raise RuntimeError("HTTP 502")
        return states[number]

    def close(number: int, body: str) -> None:
        if number in fail:
            raise RuntimeError("HTTP 403: Resource not accessible by integration")
        closed.append((number, body))

    lines, failed = REPORT.close_promoted(COMMITS, run_url="https://x/1", look=look, close=close)
    return closed, lines, failed


def test_a_promotion_closes_each_open_issue_once_and_names_its_commits() -> None:
    closed, lines, failed = promoted({1: "open", 2: "open", 3: "open"})
    assert [number for number, _ in closed] == [1, 2, 3]
    body = dict(closed)[1]
    # the subject outside the code marks, so GitHub links the PR it names
    assert body == (
        "On `main` ([run](https://x/1)):\n\n"
        "- `aaaaaaa` web: one (#1) (#10)\n"
        "- `ccccccc` web: more of one (#1) (#12)"
    )
    assert not failed
    assert lines == ["Closed #1.", "Closed #2.", "Closed #3."]


def test_a_closed_issue_a_pull_request_and_a_missing_number_are_skipped() -> None:
    closed, lines, failed = promoted({1: "closed", 2: "pull request", 3: "missing"})
    assert closed == []
    assert not failed
    assert lines == [
        "#1 is closed already: left alone.",
        "#2 is a pull request: left alone.",
        "#3 is missing: left alone.",
    ]


def test_an_issue_that_cannot_be_read_or_closed_is_reported_and_the_rest_still_close() -> None:
    closed, lines, failed = promoted({1: "boom", 2: "open", 3: "open"}, fail=frozenset({2}))
    assert [number for number, _ in closed] == [3]
    assert failed
    assert lines == [
        "#1 could not be closed: HTTP 502",
        "#2 could not be closed: HTTP 403: Resource not accessible by integration",
        "Closed #3.",
    ]


def closes(commits: list[tuple[str, str, str]]) -> tuple[list[int], list[str]]:
    closed: list[int] = []
    lines, _ = REPORT.close_promoted(
        commits, run_url="u", look=lambda n: "open", close=lambda n, _body: closed.append(n)
    )
    return closed, lines


A = "a1b2c3d" + "4" * 33  # the full hash a revert names; the log gives its short form


def test_a_commit_reverted_in_the_same_window_closes_nothing() -> None:
    """A fix PR reverted A, so A's work is not on main, though both commits move (#1685)."""
    closed, lines = closes(
        [
            ("a1b2c3d", "web: one (#12) (#30)", "Closes #12\nCloses #13"),
            ("bbbbbbb", "web: two (#14) (#31)", "Closes #14"),
            ("ccccccc", "ci: the fix (#41) (#32)", f"Closes #41\nReverts {A} (#12, #13)"),
        ]
    )
    assert closed == [14, 41]
    assert lines == [
        "#12 left open: only reverted commits name it.",
        "#13 left open: only reverted commits name it.",
        "Closed #14.",
        "Closed #41.",
    ]


def test_an_issue_another_promoted_commit_closes_still_closes() -> None:
    """The change landed again after its revert: that commit's line counts."""
    closed, lines = closes(
        [
            ("a1b2c3d", "web: one (#12) (#30)", "Closes #12"),
            ("ccccccc", "ci: the fix (#41) (#32)", f"Reverts {A} (#12)"),
            ("ddddddd", "web: one again (#12) (#33)", "Closes #12"),
        ]
    )
    assert (closed, lines) == ([12], ["Closed #12."])


def test_a_reverted_revert_gives_the_first_commit_its_lines_back() -> None:
    fix = "c" * 7 + "9" * 33
    closed, _ = closes(
        [
            ("a1b2c3d", "web: one (#12) (#30)", "Closes #12"),
            ("ccccccc", "ci: the fix (#32)", f"Reverts {A} (#12)"),
            ("eeeeeee", "ci: undo the fix (#33)", f"Reverts {fix}"),
        ]
    )
    assert closed == [12]


@pytest.mark.parametrize(
    "body",
    [
        f"The fix reverts {A}.",
        f"> Reverts {A} (#12)",
        f"```\nReverts {A} (#12)\n```",
        f"Reverts {A} and more",
        "Reverts a1b2c3",  # too short to name a commit
        f"Reverts {'f' * 40} (#12)",  # a commit this promotion does not move
    ],
)
def test_only_a_revert_line_of_its_own_for_a_promoted_commit_keeps_an_issue_open(
    body: str,
) -> None:
    closed, _ = closes(
        [("a1b2c3d", "web: one (#12) (#30)", "Closes #12"), ("ccccccc", "ci: fix", body)]
    )
    assert closed == [12]


def test_a_promotion_that_names_no_issue_says_so() -> None:
    lines, failed = REPORT.close_promoted(
        [("ddddddd", "docs: nothing", "")], run_url="u", look=lambda n: "open", close=print
    )
    assert (lines, failed) == (["The promoted commits name no issue to close."], False)


class Done:
    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


@pytest.mark.parametrize(
    ("done", "state"),
    [
        (Done(stdout="open false\n"), "open"),
        (Done(stdout="closed false\n"), "closed"),
        (Done(stdout="open true\n"), "pull request"),
        (Done(stdout="closed true\n"), "pull request"),
        (Done(1, stderr="gh: Not Found (HTTP 404)"), "missing"),
        (Done(1, stderr="gh: This issue was deleted (HTTP 410)"), "missing"),
    ],
)
def test_an_issue_is_open_closed_a_pull_request_or_missing(done: Done, state: str) -> None:
    calls: list[tuple[str, ...]] = []

    def run(*args: str) -> Done:
        calls.append(args)
        return done

    assert REPORT.issue_state("o/r", 12, run) == state
    assert calls[0][:2] == ("api", "repos/o/r/issues/12")


def test_an_issue_that_cannot_be_read_is_an_error_and_not_missing() -> None:
    with pytest.raises(RuntimeError, match="502"):
        REPORT.issue_state("o/r", 12, lambda *args: Done(1, stderr="gh: Bad Gateway (HTTP 502)"))


@pytest.mark.parametrize("answer", ["", "open", "open false extra", "null false"])
def test_an_answer_that_is_no_state_is_that_issues_trouble_only(answer: str) -> None:
    """Any other error would end the step before the remaining issues and the summary."""
    with pytest.raises(RuntimeError, match="gh answered"):
        REPORT.issue_state("o/r", 12, lambda *args: Done(stdout=answer))


def test_the_promote_job_closes_what_the_commits_since_the_old_main_name(
    monkeypatch, tmp_path: Path
) -> None:
    """The whole second form, on a real history: two commits past the old main, read with git
    as the job reads them."""

    def git(*args: str) -> str:
        who = ["-c", "user.name=t", "-c", "user.email=t@example.org"]
        return subprocess.run(
            ["git", "-C", str(tmp_path), *who, *args],  # noqa: S607
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    git("init", "-q")
    git("commit", "-q", "--allow-empty", "-m", "old\n\nCloses #1")
    old = git("rev-parse", "HEAD")
    git("commit", "-q", "--allow-empty", "-m", "web: two (#2) (#20)\n\na\x1fb\n\nCloses #2")
    git("commit", "-q", "--allow-empty", "-m", "web: three (#3) (#30)\n\nCloses #3\nCloses #4")
    new = git("rev-parse", "HEAD")
    calls: list[tuple[str, ...]] = []

    def quiet(*args: str) -> Done:
        calls.append(args)
        if args[0] == "api":
            return Done(stdout="closed false\n" if args[1].endswith("/3") else "open false\n")
        return Done(1, stderr="HTTP 403") if args[2] == "4" else Done()

    summary = tmp_path / "summary.md"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(REPORT, "quiet_gh", quiet)
    monkeypatch.setenv("REPO", "o/r")
    monkeypatch.setenv("SHA", new)
    monkeypatch.setenv("RUN_URL", "https://x/1")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(sys, "argv", ["integration_report.py", "--promoted", old])
    with pytest.raises(SystemExit) as stopped:
        REPORT.main()
    assert stopped.value.code == 1  # one issue could not be closed; the step is allowed to fail
    closes = [call for call in calls if call[:2] == ("issue", "close")]
    assert [call[2] for call in closes] == ["2", "4"]  # 1 is before the old main, 3 is closed
    assert "web: two (#2) (#20)" in closes[0][closes[0].index("--comment") + 1]
    assert summary.read_text(encoding="utf-8").splitlines() == [
        "Closed #2.",
        "#3 is closed already: left alone.",
        "#4 could not be closed: HTTP 403",
    ]


def test_the_promote_job_must_name_the_old_main(monkeypatch) -> None:
    monkeypatch.setenv("REPO", "o/r")
    monkeypatch.setenv("SHA", "f" * 40)
    monkeypatch.setattr(sys, "argv", ["integration_report.py", "--promoted"])
    with pytest.raises(SystemExit, match="--promoted OLD_MAIN"):
        REPORT.main()


def test_no_run_reruns_a_test_until_the_full_run_on_integration_asks_for_it() -> None:
    """The plugin is installed but unloaded by default, so the precheck, the PR run, the
    nightly and the isolate runs still show every flake (docs/adr/0001)."""
    settings = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    addopts = settings["tool"]["pytest"]["ini_options"]["addopts"]
    assert addopts[addopts.index("-p") + 1] == "no:rerunfailures"
    asked = [
        path.name
        for path in [*(ROOT / ".github" / "workflows").glob("*.yml"), ROOT / "scripts/precheck.sh"]
        # CI passes it only when the integration workflow calls it (test_integration_workflows)
        if "--reruns" in path.read_text(encoding="utf-8") and path.name != "ci.yml"
    ]
    assert asked == []
