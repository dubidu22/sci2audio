"""The running app's lock file (#641): a small JSON file with the server's port, its
process and a random token, for its owner alone; and whether a process still runs."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import platformdirs
import pytest

from sci2audio.app import instance
from sci2audio.app.instance import (
    LOCK_NAME,
    Instance,
    InstanceFile,
    default_instance_file,
    new_instance,
    process_runs,
)

TOKEN = "i" * 43


def test_the_lock_holds_the_port_the_process_and_a_token_and_nothing_else(tmp_path: Path) -> None:
    file = InstanceFile(tmp_path / "data" / LOCK_NAME)  # the folder is made
    assert file.read() is None
    file.write(Instance(port=8123, pid=4711, token=TOKEN))
    assert json.loads(file.path.read_text(encoding="utf-8")) == {
        "port": 8123,
        "pid": 4711,
        "token": TOKEN,
    }
    assert file.read() == Instance(8123, 4711, TOKEN)
    assert [path.name for path in file.path.parent.iterdir()] == [LOCK_NAME]  # no partial file


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX modes; Windows keeps it in the profile")
def test_the_lock_is_for_its_owner_alone(tmp_path: Path) -> None:
    file = InstanceFile(tmp_path / LOCK_NAME)
    file.write(Instance(8123, 4711, TOKEN))
    assert file.path.stat().st_mode & 0o777 == 0o600
    file.write(Instance(8124, 4712, TOKEN))  # replaced, never widened
    assert file.path.stat().st_mode & 0o777 == 0o600


def test_a_new_instance_is_this_process_with_a_fresh_token() -> None:
    first, second = new_instance(8123), new_instance(8123)
    assert (first.port, first.pid) == (8123, os.getpid())
    assert len(first.token) >= 32
    assert first.token != second.token


@pytest.mark.parametrize(
    "text",
    [
        "",
        "not json",
        "[]",
        '{"port": 8123, "pid": 4711}',  # no token
        '{"port": "8123", "pid": 4711, "token": "' + TOKEN + '"}',
        '{"port": 0, "pid": 4711, "token": "' + TOKEN + '"}',
        '{"port": 70000, "pid": 4711, "token": "' + TOKEN + '"}',
        '{"port": 8123, "pid": -1, "token": "' + TOKEN + '"}',
        '{"port": 8123, "pid": true, "token": "' + TOKEN + '"}',
        '{"port": 8123, "pid": 4711, "token": "short"}',
        '{"port": 8123, "pid": 4711, "token": "' + "é" * 40 + '"}',  # no header could carry it
    ],
)
def test_a_lock_that_cannot_be_read_counts_as_none(tmp_path: Path, text: str) -> None:
    file = InstanceFile(tmp_path / LOCK_NAME)
    file.path.write_text(text, encoding="utf-8")
    assert file.read() is None
    (tmp_path / "folder").mkdir()
    assert InstanceFile(tmp_path / "folder").read() is None  # a folder, not a file


def test_a_lock_is_removed_only_by_the_app_that_wrote_it(tmp_path: Path) -> None:
    file = InstanceFile(tmp_path / LOCK_NAME)
    mine, other = Instance(8123, 4711, TOKEN), Instance(8124, 4712, "o" * 43)
    file.remove(mine)  # nothing there: no error
    file.write(other)  # another app replaced a lock it took for stale
    file.remove(mine)
    assert file.read() == other
    file.remove(other)
    assert not file.path.exists()


def test_the_lock_tells_how_long_ago_it_was_written(tmp_path: Path) -> None:
    file = InstanceFile(tmp_path / LOCK_NAME)
    assert file.age() is None
    file.write(Instance(8123, 4711, TOKEN))
    old = time.time() - 100
    os.utime(file.path, (old, old))
    age = file.age()
    assert age is not None
    assert 99 < age < 160


def test_one_start_at_a_time_looks_at_the_lock(tmp_path: Path) -> None:
    file = InstanceFile(tmp_path / LOCK_NAME)
    with file.guard(wait=1) as first:
        assert first
        with InstanceFile(file.path).guard(wait=0.2) as second:
            assert not second  # the other start still looks
    with file.guard(wait=1) as again:
        assert again
    assert file.read() is None  # the guard is a file of its own, never the lock


def test_the_lock_is_in_the_user_data_folder() -> None:
    # the name bound when this file was loaded: the real one, which tests/conftest.py
    # replaces in the module for every test
    path = default_instance_file()
    assert path == platformdirs.user_data_path("sci2audio", appauthor=False) / LOCK_NAME


def test_no_test_looks_at_the_persons_own_lock(tmp_path_factory: pytest.TempPathFactory) -> None:
    path = instance.default_instance_file()
    assert path.name == LOCK_NAME
    assert tmp_path_factory.getbasetemp() in path.parents


def test_a_process_that_ended_no_longer_runs() -> None:
    assert process_runs(os.getpid())
    child = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"],
                             stdin=subprocess.PIPE)  # fmt: skip
    try:
        assert process_runs(child.pid)
    finally:
        child.communicate(b"")
    assert child.returncode == 0
    assert not process_runs(child.pid)
    assert not process_runs(0)
    assert not process_runs(-5)
