"""The time limit of a fast test (#1020), checked in a separate pytest process: with
`--time-limit RULES` an unmarked test whose setup, call and teardown together take longer
than the limit RULES states fails the run; a test RULES lists as an exception, and a `slow`
or `benchmark` test, does not. Without the option nothing is timed, so a loaded laptop or a
slower system never fails on time."""

from __future__ import annotations

import re
from pathlib import Path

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


@pytest.mark.slow
def test_marked_slow():
    time.sleep(0.4)


@pytest.mark.benchmark
def test_marked_benchmark():
    time.sleep(0.4)
"""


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
    result.assert_outcomes(passed=8, errors=2)
    result.stdout.fnmatch_lines(
        [
            "*ERROR at teardown of test_over *",
            "*test_made_up.py::test_over took *s, over the 0.3 s limit of a fast test*",
            "*ERROR at teardown of test_over_with_its_setup *",
        ]
    )
    for spared in ("test_fast", "test_listed", "test_marked_slow", "test_marked_benchmark"):
        assert f"ERROR at teardown of {spared} " not in result.stdout.str()


def test_without_the_option_nothing_is_timed(pytester: pytest.Pytester) -> None:
    made_up(pytester)
    result = pytester.runpytest_subprocess()
    result.assert_outcomes(passed=8)


def test_the_limit_holds_under_xdist(pytester: pytest.Pytester) -> None:
    made_up(pytester)
    result = pytester.runpytest_subprocess("--time-limit", "tests.md", "-n", "2")
    result.assert_outcomes(passed=8, errors=2)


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
    section = RULES.read_text(encoding="utf-8").split("\n## Time limit\n", 1)[1]
    section = section.split("\n## ", 1)[0]
    exceptions = re.findall(r"^\s+- `([^`]+)`: \S", section, re.M)
    assert exceptions
    for exception in exceptions:
        path, name = exception.split("::")
        source = (ROOT / path).read_text(encoding="utf-8")
        assert re.search(rf"^def {re.escape(name)}\(", source, re.M), exception
