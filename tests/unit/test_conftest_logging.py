"""The root logger's handlers from test to test, checked in a separate pytest process (#2390):
a program's `main` sets up on the root logger what it prints of Python's logging, for the rest
of its process, so a test that runs one would change what every later test on its worker
prints. Each test leaves the root logger's handlers as it found them."""

from __future__ import annotations

from pathlib import Path

import pytest

CONFTEST = Path(__file__).parents[1] / "conftest.py"
MARKERS = """
[pytest]
markers =
    benchmark: speed measurement
    every_pdf_read: reads every PDF
"""
BODY = """
import logging

import pytest

from sci2audio.app import own_warnings_only


@pytest.fixture(scope="module", autouse=True)
def longer():
    handler = logging.NullHandler()
    logging.getLogger().addHandler(handler)
    yield handler
    logging.getLogger().removeHandler(handler)


def test_sets_up_what_a_program_prints(capsys):
    own_warnings_only()
    logging.getLogger("sci2audio.web").warning("ours")
    assert capsys.readouterr().err == "ours\\n"


def test_prints_nothing_of_it_afterwards(capsys, caplog, longer):
    logging.getLogger("sci2audio.web").warning("ours")
    assert capsys.readouterr().err == ""
    assert caplog.messages == ["ours"]
    assert longer in logging.getLogger().handlers
"""


def test_what_a_test_sets_up_on_the_root_logger_is_gone_for_the_next_test(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)  # this run may be a worker itself
    pytester.makeini(MARKERS)
    pytester.makeconftest(CONFTEST.read_text(encoding="utf-8"))
    pytester.makepyfile(test_made_up=BODY)
    result = pytester.runpytest_subprocess()
    result.assert_outcomes(passed=2)
