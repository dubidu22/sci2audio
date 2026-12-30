"""PDF reads shared by the test workers of a run, checked in a separate pytest process
(#3022): a file one worker read is not read again by another, nor are its page labels."""

from __future__ import annotations

from pathlib import Path

import pytest

TESTS = Path(__file__).parents[1]
MARKERS = """
[pytest]
markers =
    benchmark: speed measurement
    every_pdf_read: reads every PDF
"""
BODY = """
import os
import pickle
import time
from pathlib import Path

import pytest

from sci2audio.extraction import extract_pdf, isolate

HERE = Path(__file__).parent
PAPER = Path(PAPER_PATH)


@pytest.fixture
def children(monkeypatch):
    started = []
    real = isolate.run

    def counted(target, *args, **kwargs):
        started.append(target.__name__)
        return real(target, *args, **kwargs)

    monkeypatch.setattr(isolate, "run", counted)
    return started


def test_one_worker_reads(children):
    content = extract_pdf(PAPER)
    assert children == ["_read_file", "_labels_of_file"]
    assert extract_pdf(PAPER) == content
    assert len(children) == 2
    (HERE / "part").write_bytes(pickle.dumps((os.environ["PYTEST_XDIST_WORKER"], content)))
    (HERE / "part").replace(HERE / "read")


def test_another_worker_does_not(children):
    end = time.monotonic() + 60
    while not (HERE / "read").exists():
        assert time.monotonic() < end, "the other worker read nothing"
        time.sleep(0.02)
    worker, content = pickle.loads((HERE / "read").read_bytes())
    assert worker != os.environ["PYTEST_XDIST_WORKER"]
    assert extract_pdf(PAPER) == content
    assert children == []


@pytest.mark.every_pdf_read
def test_a_test_of_the_reader_always_reads(children):
    extract_pdf(PAPER)
    assert children == ["_read_file", "_labels_of_file"]
"""


@pytest.mark.timeout(120)
def test_a_pdf_one_worker_read_is_not_read_by_another(pytester: pytest.Pytester) -> None:
    paper = TESTS / "corpus" / "papers" / "acl2023-chi-plue.pdf"
    pytester.makeini(MARKERS)
    pytester.makeconftest((TESTS / "conftest.py").read_text(encoding="utf-8"))
    pytester.makepyfile(test_made_up=BODY.replace("PAPER_PATH", repr(str(paper))))
    result = pytester.runpytest_subprocess("-n", "2")
    result.assert_outcomes(passed=3)
