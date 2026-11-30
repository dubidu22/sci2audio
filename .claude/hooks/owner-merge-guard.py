#!/usr/bin/env python3
"""Claude Code PreToolUse hook: stops a direct merge call and points to the merge command.

Since the cutover to integration (docs/adr/0001) an agent merges only with
`uv run python scripts/merge_pr.py PR`, which checks the PR at that moment: not from a fork, into
integration, the gate green, the circuit breaker, the reviews of a risk:high PR, and no file only the
owner merges. A direct call would skip all of that, so this hook stops it (exit 2): `gh pr merge`,
`gh api .../pulls/N/merge`, a `gh api graphql` merge mutation and the GitHub MCP merge and auto-merge
tools. It stops accidents, not intent: a session that edits this file on its own branch runs the edited
copy, and a merge inside `bash -c` or a script is not seen, which is how the merge command itself passes.
"""
import json
import os
import re
import shlex
import sys

OPERATORS = "();<>|&\n"  # a newline ends a command, as in the shell
# words that can stand before the program of a simple command
PREFIXES = {"env", "time", "timeout", "command", "exec", "nohup", "if", "then", "else", "elif", "do", "while", "until",
            "!", "{"}
# gh flags that take a value, so the value is not mistaken for the PR
VALUE_FLAGS = {"-R", "--repo", "-b", "--body", "-F", "--body-file", "-t", "--subject", "-A", "--author-email",
               "--match-head-commit", "-X", "--method", "-f", "--raw-field", "--field", "-H", "--header", "-q", "--jq"}
USE = ("Merge it with `uv run python scripts/merge_pr.py PR` (into integration only), or, where that refuses,"
       " tell the owner the PR is ready, with its number. Do not merge it another way.")


def simple_commands(command):
    """The shell command split into simple commands, each a list of words; None if it cannot be parsed."""
    try:
        lexer = shlex.shlex(command.replace("\\\n", " "), posix=True, punctuation_chars=OPERATORS)
        lexer.whitespace = " \t\r"  # not the newline: it separates commands
        lexer.whitespace_split = True
        words = list(lexer)
    except ValueError:
        return None
    out, cur = [], []
    for w in words:
        if w and set(w) <= set(OPERATORS):  # an operator (&&, ;, a newline, a redirection) ends the command
            out.append(cur)
            cur = []
        else:
            cur.append(w)
    return [c for c in out + [cur] if c]


def gh_merge(words):
    """For one simple command: None if it is no merge, else (pr or "", "owner/repo" or "", reason if unreadable)."""
    env_repo = ""
    while words and (words[0] in PREFIXES or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0])
                     or (words[0].startswith("-") and words[0] != "-")  # env -i, time -p
                     or re.fullmatch(r"\d+(\.\d+)?[smhd]?", words[0])):  # timeout 60
        if words[0].startswith("GH_REPO="):
            env_repo = words[0].split("=", 1)[1]
        words = words[1:]
    if not words or os.path.basename(words[0]) != "gh":
        return None
    repo, positional, i = env_repo, [], 1
    while i < len(words):
        w = words[i]
        if w in ("-R", "--repo") and i + 1 < len(words):
            repo, i = words[i + 1], i + 2
            continue
        if w.startswith("--repo="):
            repo = w.split("=", 1)[1]
        elif w in VALUE_FLAGS:
            i += 1
        elif not w.startswith("-"):
            positional.append(w)
        i += 1
    if positional[:2] == ["pr", "merge"]:
        return (positional[2] if len(positional) > 2 else ""), repo, ""
    if positional[:1] == ["api"] and len(positional) > 1:
        m = re.search(r"repos/([^/]+/[^/]+)/pulls/(\d+)/merge\b", positional[1])
        if m:
            return m.group(2), m.group(1), ""
        if positional[1] == "graphql" and re.search(r"mergePullRequest|enablePullRequestAutoMerge", " ".join(words)):
            return "", repo, "a GraphQL merge names the PR by its node id, which this guard cannot check"
    return None


def merge_target(tool, args):
    """(pr, repo, reason) for a merge call, or None."""
    if tool.startswith("mcp__"):
        name = tool.lower()
        if name.endswith("set_auto_merge"):  # the desktop app's tool: on would merge unchecked, off merges nothing
            return None if args.get("enabled") is False else ("", "", "auto-merge would merge the PR without the merge command")
        if "github" not in name or "merge" not in name or "disable" in name:  # turning auto-merge off merges nothing
            return None
        pr = args.get("pullNumber") or args.get("pull_number") or args.get("number") or ""
        repo = f"{args['owner']}/{args['repo']}" if args.get("owner") and args.get("repo") else ""
        return str(pr), repo, "" if pr else "the call names no pull request number"
    command = args.get("command", "")
    parts = simple_commands(command)
    if parts is None:
        return ("", "", "the command could not be parsed") if re.search(r"\bgh\b.*\bmerge", command) else None
    for words in parts:
        found = gh_merge(words)
        if found:
            return found
    return None


def main():
    data = json.load(sys.stdin)
    target = merge_target(data.get("tool_name", ""), data.get("tool_input") or {})
    if target is None:
        return 0
    pr, _repo, reason = target
    what = f"a direct merge of PR {pr}" if pr else "a direct merge"
    print(f"Merge stopped: {reason or what} skips the checks of the merge command. {USE}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
