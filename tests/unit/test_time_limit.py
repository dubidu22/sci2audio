"""The time limit of a fast test (#1020), checked in a separate pytest process: with
`--time-limit RULES` an unmarked test whose setup, call and teardown together take longer
than the limit RULES states fails the run; a test RULES lists as an exception, and a `slow`
or `benchmark` test, does not. Without the option nothing is timed, so a loaded laptop or a
slower system never fails on time."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONFTEST = ROOT / "tests" / "conftest.py"
RULES = ROOT / ".claude" / "rules" / "tests.md"
MARKERS = """
[pytest]
markers =
    slow: made up
    benchmark: made up
"""

MADE_UP_RULES = """# Tests

## Time limit

- An unmarked test takes at most **0.3 s** on Linux CI.
- Exceptions:
  - `test_made_up.py::test_listed`: made up, slow on purpose
  - `test_made_up.py::test_listed_cases`: every case of it

## Quarantine

- `test_made_up.py::test_over`: a bullet of another section is no exception
"""

BODY = """
import time

import pytest


@pytest.fixture
def slow_setup():
    time.sleep(0.25)


def test_fast():
    pass


def test_over():
    time.sleep(0.4)


def test_over_with_its_setup(slow_setup):
    time.sleep(0.1)


def test_listed():
    time.sleep(0.4)


@pytest.mark.parametrize("case", [1, 2])
def test_listed_cases(case):
    time.sleep(0.4)


def test_over_and_failing():
    time.sleep(0.4)
    assert False


@pytest.mark.slow
def test_marked_slow():
    time.sleep(0.4)


@pytest.mark.benchmark
def test_marked_benchmark():
    time.sleep(0.4)
"""


def conftest() -> ModuleType:
    """tests/conftest.py as a module: tests/ is no package, so it is loaded from its file."""
    spec = importlib.util.spec_from_file_location("conftest_of_tests", CONFTEST)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def made_up(pytester: pytest.Pytester, rules: str = MADE_UP_RULES) -> None:
    pytester.makeini(MARKERS)
    # the PDF fixture's first import would count towards the first test's setup
    preload = "import sci2audio.extraction.isolate, sci2audio.extraction.pdf\n"
    pytester.makeconftest(preload + CONFTEST.read_text(encoding="utf-8"))
    pytester.makepyfile(test_made_up=BODY)
    (pytester.path / "tests.md").write_text(rules, encoding="utf-8")


def test_an_unmarked_test_over_the_limit_fails_the_run(pytester: pytest.Pytester) -> None:
    made_up(pytester)
    result = pytester.runpytest_subprocess("--time-limit", "tests.md")
    result.assert_outcomes(passed=8, failed=1, errors=2)
    result.stdout.fnmatch_lines(
        [
            "*ERROR at teardown of test_over *",
            "*test_made_up.py::test_over took *s, over the 0.3 s limit of a fast test*",
            "*ERROR at teardown of test_over_with_its_setup *",
        ]
    )
    # failed, and so reported once: no second report for its time
    assert "ERROR at teardown of test_over_and_failing " not in result.stdout.str()
    for spared in ("test_fast", "test_listed", "test_marked_slow", "test_marked_benchmark"):
        assert f"ERROR at teardown of {spared} " not in result.stdout.str()


def test_without_the_option_nothing_is_timed(pytester: pytest.Pytester) -> None:
    made_up(pytester)
    result = pytester.runpytest_subprocess()
    result.assert_outcomes(passed=8, failed=1)


def test_the_limit_holds_under_xdist(pytester: pytest.Pytester) -> None:
    made_up(pytester)
    result = pytester.runpytest_subprocess("--time-limit", "tests.md", "-n", "2")
    result.assert_outcomes(passed=8, failed=1, errors=2)


# The two files below sleep for seconds, not tenths, under a limit of 2 s: a loaded runner
# adds half a second to a test in parts (seen on macOS, #1477), which a limit of 0.3 s
# cannot tell from the time counted twice.
ROOMY_RULES = MADE_UP_RULES.replace("**0.3 s**", "**2 s**")

SUBTESTS = """
import time


def test_in_parts(subtests):
    for part in range(3):
        with subtests.test(part=part):
            time.sleep(0.4)
"""

SECOND_TRIES = """
import time
from pathlib import Path


def first_try(name):
    seen = Path(__file__).with_name(name)
    if seen.exists():
        return False
    seen.write_text("", encoding="utf-8")
    return True


def test_quick_twice():
    time.sleep(0.5)
    assert not first_try("quick")


def test_slow_on_its_second_try():
    assert not first_try("slow")
    time.sleep(2.3)
"""


def test_the_time_of_a_subtest_is_counted_once(pytester: pytest.Pytester) -> None:
    """Each subtest makes a report of its own for the call, and the test's own report of
    the call covers them all: summed, a test in parts would count twice (#1475)."""
    made_up(pytester, ROOMY_RULES)
    pytester.makepyfile(test_made_up=SUBTESTS)
    result = pytester.runpytest_subprocess("--time-limit", "tests.md")
    assert result.ret == pytest.ExitCode.OK
    assert "ERROR at teardown" not in result.stdout.str()


def test_a_second_try_is_timed_on_its_own(pytester: pytest.Pytester) -> None:
    """The full run tries a failed test once more: the try that counts is judged by its
    own time, neither spared for the first one's failure nor charged its seconds."""
    made_up(pytester, ROOMY_RULES)
    pytester.makepyfile(test_made_up=SECOND_TRIES)
    result = pytester.runpytest_subprocess(
        "--time-limit", "tests.md", "-p", "rerunfailures", "--reruns", "1"
    )
    result.assert_outcomes(passed=2, errors=1)
    assert result.parseoutcomes()["rerun"] == 2
    result.stdout.fnmatch_lines(["*ERROR at teardown of test_slow_on_its_second_try *"])
    assert "ERROR at teardown of test_quick_twice " not in result.stdout.str()


@pytest.mark.parametrize(
    "rules",
    [
        "# Tests\n\n- An unmarked test takes at most **0.3 s** on Linux CI.\n",
        "# Tests\n\n## Time limit\n\n- An unmarked test is quick.\n",
        "# Tests\n\n## Time limit\n\n- at most **0.3 s**\n  - `test_made_up.py::test_listed`\n",
    ],
    ids=["no section", "no number", "an exception without its reason"],
)
def test_rules_the_check_cannot_read_stop_the_run(pytester: pytest.Pytester, rules: str) -> None:
    made_up(pytester, rules)
    result = pytester.runpytest_subprocess("--time-limit", "tests.md")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*tests.md*"])


def test_every_exception_in_the_rules_names_a_test_that_exists() -> None:
    """A renamed or removed test would leave its exception behind, unseen, since a shard
    holds a third of the tests and an unknown name spares nothing."""
    _, exceptions = conftest().read_time_limit(RULES)  # the check's own reading of the rules
    assert exceptions
    for exception in exceptions:
        path, *scopes = exception.split("::")
        source = (ROOT / path).read_text(encoding="utf-8")
        *classes, name = scopes
        for scope in classes:
            assert re.search(rf"^class {re.escape(scope)}\b", source, re.M), exception
        assert re.search(rf"^\s*(async )?def {re.escape(name)}\(", source, re.M), exception


def test_an_exception_bullet_never_runs_past_a_blank_line() -> None:
    found = conftest().EXCEPTION.findall("- Exceptions:\n\n  - `a::b`: why\n")
    assert found == [("a::b", ": why")]
