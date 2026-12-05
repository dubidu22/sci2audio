"""The lint-imports pre-commit hook (#1761): a commit in a git worktree runs the layer check
from the clone's .venv, as scripts/precheck.sh does, instead of `uv run` building a second
1.5 GB .venv in the worktree; in the clone itself it stays `uv run lint-imports`."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / "scripts" / "lint_imports_hook.sh"
BASH = shutil.which("bash")
GIT = shutil.which("git")

pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or BASH is None or GIT is None,
    reason="the hook's entry script runs in bash",
)

# A stand-in for a program: it writes where it ran, with which PYTHONPATH and arguments, and
# exits with the code the test asks for
RECORDER = """#!/usr/bin/env bash
printf '%s\\n%s\\n%s\\n' "$PWD" "${{PYTHONPATH-}}" "$*" > "{record}"
exit {code}
"""


def write_program(path: Path, record: Path, code: int = 0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(RECORDER.format(record=record, code=code), encoding="utf-8")
    path.chmod(0o755)


def git(cwd: Path, *args: str) -> None:
    subprocess.run([str(GIT), *args], cwd=cwd, check=True, capture_output=True, env=clean_env())


def clean_env() -> dict[str, str]:
    # a test run from inside a git hook would otherwise point git at this repository
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    """A clone with its .venv and one commit, and a fake `uv` first on PATH."""
    clone = tmp_path.resolve() / "clone"
    (clone / "src").mkdir(parents=True)
    (clone / "src" / "x.py").write_text("", encoding="utf-8")
    git(clone, "init", "-q")
    git(clone, "add", ".")
    git(clone, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
    write_program(clone / ".venv" / "bin" / "lint-imports", tmp_path / "clone-venv.txt")
    write_program(tmp_path / "path" / "uv", tmp_path / "uv.txt")
    return clone


def run_hook(cwd: Path, tmp_path: Path) -> subprocess.CompletedProcess[str]:
    env = clean_env() | {
        "PATH": f"{tmp_path / 'path'}{os.pathsep}{os.environ['PATH']}",
        "PYTHONPATH": "/somewhere/else",
    }
    return subprocess.run(
        [str(BASH), str(HOOK)], cwd=cwd, env=env, capture_output=True, text=True, check=False
    )


def recorded(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def test_in_a_worktree_the_hook_runs_the_clones_lint_imports_and_builds_no_venv(
    clone: Path, tmp_path: Path
) -> None:
    worktree = tmp_path.resolve() / "wt"
    git(clone, "worktree", "add", "-q", "--detach", str(worktree))

    done = run_hook(worktree, tmp_path)

    assert done.returncode == 0, done.stderr
    assert not (worktree / ".venv").exists()
    assert not (tmp_path / "uv.txt").exists()
    # the layer check ran, in the worktree, on the worktree's own src
    assert recorded(tmp_path / "clone-venv.txt") == [str(worktree), str(worktree / "src"), ""]


def test_a_worktree_with_its_own_venv_uses_it(clone: Path, tmp_path: Path) -> None:
    worktree = tmp_path.resolve() / "wt"
    git(clone, "worktree", "add", "-q", "--detach", str(worktree))
    write_program(worktree / ".venv" / "bin" / "lint-imports", tmp_path / "own-venv.txt")

    done = run_hook(worktree, tmp_path)

    assert done.returncode == 0, done.stderr
    assert recorded(tmp_path / "own-venv.txt")[0] == str(worktree)
    assert not (tmp_path / "clone-venv.txt").exists()
    assert not (tmp_path / "uv.txt").exists()


def test_a_failing_layer_check_fails_the_hook(clone: Path, tmp_path: Path) -> None:
    worktree = tmp_path.resolve() / "wt"
    git(clone, "worktree", "add", "-q", "--detach", str(worktree))
    write_program(clone / ".venv" / "bin" / "lint-imports", tmp_path / "clone-venv.txt", code=1)

    assert run_hook(worktree, tmp_path).returncode == 1


def test_a_worktree_of_a_clone_without_a_venv_stops_and_builds_none(
    clone: Path, tmp_path: Path
) -> None:
    worktree = tmp_path.resolve() / "wt"
    git(clone, "worktree", "add", "-q", "--detach", str(worktree))
    shutil.rmtree(clone / ".venv")

    done = run_hook(worktree, tmp_path)

    assert done.returncode != 0
    assert "uv sync" in done.stderr
    assert not (worktree / ".venv").exists()
    assert not (tmp_path / "uv.txt").exists()


def test_in_the_clone_the_hook_stays_uv_run_lint_imports(clone: Path, tmp_path: Path) -> None:
    done = run_hook(clone, tmp_path)

    assert done.returncode == 0, done.stderr
    assert recorded(tmp_path / "uv.txt") == [str(clone), "/somewhere/else", "run lint-imports"]


def test_the_pre_commit_hook_calls_the_entry_script() -> None:
    config = (ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    hook = r"^      - id: lint-imports\n(?:        .*\n)*?        entry: (.+)$"
    found = re.search(hook, config, re.M)
    assert found
    assert found[1] == "scripts/lint_imports_hook.sh"
    assert os.access(HOOK, os.X_OK)
