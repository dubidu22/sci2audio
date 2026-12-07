"""The text steps' caches under mutmut, checked in a separate pytest process (#1164): mutmut
runs the tests once on the unmutated code and then forks its workers, so a cache that run
filled would answer for every mutant. Under mutmut (`MUTANT_UNDER_TEST` set) each test starts
with every cache of `sci2audio.textprep` empty; in any other run nothing is cleared."""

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
import os

from sci2audio.textprep import readings, units


def test_fills_the_caches():
    readings._read("units", "It is 5 km away.", "en")
    assert readings._read.cache_info().currsize > 0
    assert units._compiled.cache_info().currsize > 0


def test_finds_them_as_expected():
    kept = os.environ["CACHES_KEPT"] == "yes"
    assert (readings._read.cache_info().currsize > 0) is kept
    assert (units._compiled.cache_info().currsize > 0) is kept
"""


def made_up(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)  # this run may be a worker itself
    pytester.makeini(MARKERS)
    pytester.makeconftest(CONFTEST.read_text(encoding="utf-8"))
    pytester.makepyfile(test_made_up=BODY)


def test_under_mutmut_each_test_starts_with_the_text_steps_caches_empty(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    made_up(pytester, monkeypatch)
    monkeypatch.setenv("MUTANT_UNDER_TEST", "sci2audio.textprep.units.x_spoken__mutmut_1")
    monkeypatch.setenv("CACHES_KEPT", "no")
    result = pytester.runpytest_subprocess()
    result.assert_outcomes(passed=2)


def test_outside_mutmut_the_caches_are_kept_from_test_to_test(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    made_up(pytester, monkeypatch)
    monkeypatch.delenv("MUTANT_UNDER_TEST", raising=False)
    monkeypatch.setenv("CACHES_KEPT", "yes")
    result = pytester.runpytest_subprocess()
    result.assert_outcomes(passed=2)
