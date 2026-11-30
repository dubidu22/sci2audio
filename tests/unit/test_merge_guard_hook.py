"""The merge hook (`.claude/hooks/owner-merge-guard.py`, docs/adr/0001): an agent's direct merge
call is stopped and pointed to `scripts/merge_pr.py`, which carries the checks; the merge
command itself, and everything that is no merge, passes."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / ".claude" / "hooks" / "owner-merge-guard.py"


def hook(tool: str, **tool_input: object) -> subprocess.CompletedProcess[str]:
    call = json.dumps({"tool_name": tool, "tool_input": tool_input})
    return subprocess.run(  # the hook as Claude Code runs it: the call on stdin
        [sys.executable, str(HOOK)], input=call, capture_output=True, text=True, check=False
    )


@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge 12 --squash",
        "gh pr merge",
        "cd repo && gh pr merge 12 --squash --match-head-commit abc",
        "GH_REPO=o/r gh pr merge 12",
        "gh api -X PUT repos/o/r/pulls/9/merge",
        "gh api graphql -f query='mutation { mergePullRequest(input: {}) { clientMutationId } }'",
    ],
)
def test_a_direct_merge_call_is_stopped_and_pointed_to_the_merge_command(command: str) -> None:
    done = hook("Bash", command=command)
    assert done.returncode == 2
    assert "scripts/merge_pr.py" in done.stderr
    assert "Do not merge it another way" in done.stderr


def test_a_merge_through_a_github_tool_is_stopped() -> None:
    done = hook("mcp__github__merge_pull_request", owner="o", repo="r", pullNumber=3)
    assert done.returncode == 2
    assert "scripts/merge_pr.py" in done.stderr


def test_turning_auto_merge_on_is_stopped_and_turning_it_off_is_not() -> None:
    """Auto-merge would merge the PR when its required check is green, past every other check."""
    assert hook("mcp__ccd_pr__set_auto_merge", enabled=True).returncode == 2
    assert hook("mcp__ccd_pr__set_auto_merge").returncode == 2
    assert hook("mcp__ccd_pr__set_auto_merge", enabled=False).returncode == 0


@pytest.mark.parametrize(
    "command",
    [
        "uv run python scripts/merge_pr.py 12",
        "gh pr view 12 --json state",
        "gh pr create --base integration --title 'merge the two readers'",
        "git merge origin/main",
        "echo gh pr merge",
    ],
)
def test_the_merge_command_and_everything_that_is_no_merge_pass(command: str) -> None:
    done = hook("Bash", command=command)
    assert (done.returncode, done.stderr) == (0, "")


def test_the_hook_runs_on_every_shell_command_and_github_tool() -> None:
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    (entry,) = settings["hooks"]["PreToolUse"]
    assert entry["matcher"] == "Bash|mcp__.*[Gg]it[Hh]ub.*|mcp__.*set_auto_merge"
    assert "owner-merge-guard.py" in entry["hooks"][0]["command"]
