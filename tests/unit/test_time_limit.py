"""The time limit of a fast test (#1020), checked in a separate pytest process: with
`--time-limit RULES` an unmarked test whose setup, call and teardown together take longer
than the limit RULES states fails the run; a test RULES lists as an exception fails only over
the ceiling its exception names (#1347), and a `slow` or `benchmark` test never does. Without
the option nothing is timed, so a loaded laptop or a slower system never fails on time."""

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
  - `test_made_up.py::test_listed`: made up, slow on purpose; at most **1 s**
  - `test_made_up.py::test_listed_cases`: every case of it, at most **1 s**
  - `test_made_up.py::test_listed_over_its_ceiling`: made up, at most **1 s**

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


# together over the ceiling, each case under it
@pytest.mark.parametrize("case", [1, 2, 3])
def test_listed_cases(case):
    time.sleep(0.4)


def test_listed_over_its_ceiling():
    time.sleep(1.1)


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
    result.assert_outcomes(passed=10, failed=1, errors=3)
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
    assert "ERROR at teardown of test_listed_cases" not in result.stdout.str()


def test_a_listed_test_over_its_ceiling_fails_the_run(pytester: pytest.Pytester) -> None:
    """An exception spares a test up to the ceiling it names, not whatever it takes: a
    listed test that grew from 25 s to 120 s would otherwise go unnoticed (#1347)."""
    made_up(pytester)
    result = pytester.runpytest_subprocess("--time-limit", "tests.md")
    result.stdout.fnmatch_lines(
        [
            "*ERROR at teardown of test_listed_over_its_ceiling *",
            "*test_made_up.py::test_listed_over_its_ceiling took *s, over the 1 s ceiling its "
            "exception names under 'Time limit' in .claude/rules/tests.md (#1347)*",
        ]
    )


def test_without_the_option_nothing_is_timed(pytester: pytest.Pytester) -> None:
    made_up(pytester)
    result = pytester.runpytest_subprocess()
    result.assert_outcomes(passed=10, failed=1)


def test_the_limit_holds_under_xdist(pytester: pytest.Pytester) -> None:
    made_up(pytester)
    result = pytester.runpytest_subprocess("--time-limit", "tests.md", "-n", "2")
    result.assert_outcomes(passed=10, failed=1, errors=3)


# The two files below sleep for seconds, not tenths, under a limit of 2 s: a loaded runner
# adds half a second to a test in parts (seen on macOS, #1477), which a limit of 0.3 s
# cannot tell from the time counted twice.
ROOMY_RULES = MADE_UP_RULES.replace("**0.3 s**", "**2 s**").replace("**1 s**", "**4 s**")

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
        "# Tests\n\n## Time limit\n\n- at most **0.3 s**\n"
        "  - `test_made_up.py::test_listed`: why\n",
        "# Tests\n\n## Time limit\n\n- at most **0.3 s**\n"
        "  - `test_made_up.py::test_listed`: why, at most **0.3 s**\n",
        "# Tests\n\n## Time limit\n\n- An unmarked test is quick.\n"
        "  - `test_made_up.py::test_listed`: why, at most **1 s**\n",
    ],
    ids=[
        "no section",
        "no number",
        "an exception without its reason",
        "an exception without its ceiling",
        "a ceiling not above the limit",
        "a number only in an exception",
    ],
)
def test_rules_the_check_cannot_read_stop_the_run(pytester: pytest.Pytester, rules: str) -> None:
    made_up(pytester, rules)
    result = pytester.runpytest_subprocess("--time-limit", "tests.md")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*tests.md*"])


def test_every_exception_in_the_rules_names_a_test_that_exists() -> None:
    """A renamed or removed test would leave its exception behind, unseen, since a shard
    holds a third of the tests and an unknown name spares nothing."""
    limit, exceptions = conftest().read_time_limit(RULES)  # the check's own reading
    assert exceptions
    for exception, ceiling in exceptions.items():
        assert ceiling > limit, exception  # a ceiling at or under the limit spares nothing
        path, *scopes = exception.split("::")
        source = (ROOT / path).read_text(encoding="utf-8")
        *classes, name = scopes
        for scope in classes:
            assert re.search(rf"^class {re.escape(scope)}\b", source, re.M), exception
        assert re.search(rf"^\s*(async )?def {re.escape(name)}\(", source, re.M), exception


def test_the_limit_is_never_read_from_an_exception_bullet(tmp_path: Path) -> None:
    """The limit and a ceiling are written alike; the order of the bullets must not swap
    them."""
    rules = tmp_path / "tests.md"
    rules.write_text(
        "# Tests\n\n## Time limit\n\n- Exceptions:\n"
        "  - `a.py::test_b`: why, at most **60 s**\n"
        "- An unmarked test takes at most **30 s** on Linux CI.\n",
        encoding="utf-8",
    )
    assert conftest().read_time_limit(rules) == (30.0, {"a.py::test_b": 60.0})


def test_an_exception_bullet_never_runs_past_a_blank_line() -> None:
    found = conftest().EXCEPTION.findall("- Exceptions:\n\n  - `a::b`: why\n")
    assert found == [("a::b", ": why")]
