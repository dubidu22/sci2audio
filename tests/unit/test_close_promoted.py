"""A promotion closes the issues its commits name (#1562, docs/adr/0001): the closing lines of
a commit message, which issues they name, and what is closed, skipped and reported. GitHub is
never asked here: gh and git are passed in and faked."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # a dataclass looks its module up there
    spec.loader.exec_module(module)
    return module


CLOSE = load(".github/scripts/close_promoted.py", "sci2audio_close_promoted")

# ---- the closing lines of one message --------------------------------------------------------


def test_the_merge_commands_commit_names_its_issue() -> None:
    message = "ci: a promotion closes the issues its commits name (#1562) (#1700)\n\nCloses #1562\n"
    assert CLOSE.closed_issues(message) == [1562]


def test_the_pr_number_in_the_subject_is_not_a_closing_line() -> None:
    assert CLOSE.closed_issues("web: the page fits (#12) (#34)\n") == []


def test_a_message_without_a_closing_line_names_nothing() -> None:
    message = "docs: a rule\n\nCo-authored-by: A <a@example.org>\nSee #5 and issue #6.\n"
    assert CLOSE.closed_issues(message) == []


@pytest.mark.parametrize(
    "word",
    ["Closes", "closes", "CLOSES", "Close", "Closed", "Fixes", "fix", "FIXED", "Resolves",
     "resolve", "Resolved", "Closes:", "fixes:"],
)  # fmt: skip
def test_every_closing_word_counts_in_any_case(word: str) -> None:
    assert CLOSE.closed_issues(f"subject\n\n{word} #7\n") == [7]


@pytest.mark.parametrize(
    "line",
    [
        "Closes #756, #757, #758 and #759",
        "Closes #756 #757 #758 #759",
        "Closes #756, #757, #758, and #759.",
        "Closes #756, closes #757, fixes #758 and resolves #759",
    ],
)
def test_one_line_can_name_several_issues(line: str) -> None:
    assert CLOSE.closed_issues(f"subject\n\n{line}\n") == [756, 757, 758, 759]


def test_several_lines_each_name_their_issues_once_and_in_order() -> None:
    message = "subject\n\nCloses #9\nCloses #3\nFixes #9\nResolves #12, #3\n"
    assert CLOSE.closed_issues(message) == [3, 9, 12]


def test_a_closing_line_in_the_middle_of_a_message_counts() -> None:
    message = "subject\n\nWhy this was needed.\nCloses #41\nReviewed in round 2.\n"
    assert CLOSE.closed_issues(message) == [41]


def test_a_closing_line_may_go_on_after_its_issues() -> None:
    """As the commits before the merge command wrote them: the list ends at the first word
    that is not part of it, so an issue only mentioned afterwards stays open."""
    assert CLOSE.closed_issues("s\n\nCloses #473. The fixes reach main since #436.\n") == [473]
    assert CLOSE.closed_issues("s\n\nCloses #723 (LW-01, PR B). The job writes #5.\n") == [723]
    assert CLOSE.closed_issues("s\n\nFixes #5, see #6\n") == [5]


def test_the_subject_line_can_be_a_closing_line() -> None:
    assert CLOSE.closed_issues("Fixes #88\n") == [88]


@pytest.mark.parametrize(
    "line",
    [
        "Also fixes #291 and #278",  # the word does not start the line
        "This closes #5",
        "- Closes #5",
        "Closes 5",
        "Closes # 5",
        "Closes#5",
        "Closes #5a",
        "Closes other/repo#5",
        "Closes https://github.com/o/r/issues/5",
        "Closest #5",
        "Prefixes #5",
        "Closes GH-5",
    ],
)
def test_a_line_that_does_not_start_with_the_word_and_a_number_closes_nothing(line: str) -> None:
    assert CLOSE.closed_issues(f"subject\n\n{line}\n") == []


def test_closes_inside_a_code_block_is_not_a_closing_line() -> None:
    """Decided (#1562): text in a fence shows what a line looks like, it is not said."""
    message = (
        "subject\n\nThe script writes:\n```\nCloses #5\n```\n~~~text\nFixes #6\n~~~\nCloses #7\n"
    )
    assert CLOSE.closed_issues(message) == [7]


def test_a_fence_left_open_hides_the_rest_of_the_message() -> None:
    """Leaving an issue open is the mistake a person can see and undo with one click."""
    assert CLOSE.closed_issues("subject\n\n```\nCloses #5\n\nCloses #6\n") == []


@pytest.mark.parametrize(
    "quoted",
    [
        "> Closes #5",  # a Markdown quote
        ">Closes #5",
        "    Closes #5",  # git's own indent of a quoted message, and an indented code block
        "\tCloses #5",
        " Closes #5",
    ],
)
def test_closes_inside_a_quoted_message_is_not_a_closing_line(quoted: str) -> None:
    """Decided (#1562): a revert that quotes the message of the commit it undoes must not
    close the issue that commit closed. A closing line starts in the first column."""
    message = f'Revert "web: the page fits (#5)"\n\nThis reverts abc1234, which said:\n\n{quoted}\n'
    assert CLOSE.closed_issues(message) == []


def test_a_revert_that_names_an_issue_itself_closes_that_one() -> None:
    message = 'Revert "web: the page fits (#5)"\n\n> Closes #5\n\nFixes #90\n'
    assert CLOSE.closed_issues(message) == [90]


def test_windows_line_ends_change_nothing() -> None:
    assert CLOSE.closed_issues("subject\r\n\r\nCloses #5\r\nCloses #6 \r\n") == [5, 6]


# ---- the commits of one promotion ------------------------------------------------------------

A, B, C = "a" * 40, "b" * 40, "c" * 40


def test_the_log_is_read_as_commits_with_their_whole_messages() -> None:
    log = f"{A}\nfirst (#1)\n\nCloses #1\n\x00{B}\nsecond\n\x00"
    assert CLOSE.commits(log) == [(A, "first (#1)\n\nCloses #1\n"), (B, "second\n")]
    assert CLOSE.commits("") == []


def test_each_issue_is_listed_with_every_commit_that_names_it() -> None:
    commits = [(A, "one\n\nCloses #5\nCloses #2\n"), (B, "two\n"), (C, "three\n\nFixes #5\n")]
    assert CLOSE.named(commits) == {2: [A], 5: [A, C]}


# ---- what is closed, skipped and reported ----------------------------------------------------


class Gh:
    """GitHub as the script sees it: issues by number, and every call it was sent."""

    def __init__(self, issues: dict[int, dict[str, object]], broken: tuple[str, ...] = ()) -> None:
        self.issues = issues
        self.broken = broken
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, *args: str) -> str:
        self.calls.append(args)
        if args[0] in self.broken:
            raise CLOSE.GhError("gh: Service Unavailable (HTTP 503)")
        if args[0] == "api":
            number = int(args[1].rsplit("/", 1)[1])
            if number not in self.issues:
                raise CLOSE.GhError("gh: Not Found (HTTP 404)")
            return json.dumps(self.issues[number])
        return ""

    def closed(self) -> list[tuple[str, ...]]:
        return [call for call in self.calls if call[:2] == ("issue", "close")]


def close(gh: Gh, named: dict[int, list[str]]):
    return CLOSE.close(named, repo="o/r", sha=C, run_url="https://x/run/1", run=gh)


def test_an_open_issue_is_closed_with_a_comment_naming_its_commit() -> None:
    gh = Gh({5: {"state": "open"}})
    assert close(gh, {5: [A]}) == [CLOSE.Result(5, "closed")]
    read, closing = gh.calls
    assert read == ("api", "repos/o/r/issues/5")
    assert closing[:5] == ("issue", "close", "5", "-R", "o/r")
    comment = closing[closing.index("--comment") + 1]
    assert A in comment
    assert C in comment  # where main is now
    assert "https://x/run/1" in comment


def test_an_issue_named_by_two_commits_is_closed_once_and_told_both() -> None:
    gh = Gh({5: {"state": "open"}})
    close(gh, {5: [A, B]})
    (closing,) = gh.closed()
    comment = closing[closing.index("--comment") + 1]
    assert A in comment
    assert B in comment


def test_an_issue_already_closed_is_left_alone() -> None:
    gh = Gh({5: {"state": "closed"}})
    assert close(gh, {5: [A]}) == [CLOSE.Result(5, "skipped", "already closed")]
    assert gh.closed() == []


def test_a_number_that_is_a_pull_request_is_left_alone() -> None:
    gh = Gh({5: {"state": "open", "pull_request": {"url": "https://x/pulls/5"}}})
    assert close(gh, {5: [A]}) == [CLOSE.Result(5, "skipped", "a pull request")]
    assert gh.closed() == []


def test_a_number_that_does_not_exist_is_left_alone() -> None:
    gh = Gh({})
    assert close(gh, {99999: [A]}) == [CLOSE.Result(99999, "skipped", "no such issue")]
    assert gh.closed() == []


def test_an_issue_that_cannot_be_read_is_a_failure_and_the_others_still_close() -> None:
    gh = Gh({5: {"state": "open"}, 6: {"state": "open"}})

    def flaky(*args: str) -> str:
        if args == ("api", "repos/o/r/issues/5"):
            gh.calls.append(args)
            raise CLOSE.GhError("gh: Bad Gateway (HTTP 502)")
        return gh(*args)

    results = CLOSE.close({5: [A], 6: [A]}, repo="o/r", sha=C, run_url="u", run=flaky)
    assert results == [
        CLOSE.Result(5, "failed", "gh: Bad Gateway (HTTP 502)"),
        CLOSE.Result(6, "closed"),
    ]


def test_an_issue_that_cannot_be_closed_is_a_failure_and_the_others_still_close() -> None:
    gh = Gh({5: {"state": "open"}, 6: {"state": "open"}}, broken=("issue",))
    results = close(gh, {5: [A], 6: [B]})
    assert [(result.number, result.outcome) for result in results] == [(5, "failed"), (6, "failed")]
    assert len(gh.closed()) == 2  # the first failure did not stop the second try


def test_an_answer_that_is_not_an_issue_is_a_failure_not_a_crash() -> None:
    def odd(*args: str) -> str:
        return "<html>" if args[0] == "api" else ""

    (result,) = CLOSE.close({5: [A]}, repo="o/r", sha=C, run_url="u", run=odd)
    assert (result.number, result.outcome) == (5, "failed")


# ---- the job's summary -----------------------------------------------------------------------


def test_the_summary_says_what_was_closed_skipped_and_what_failed() -> None:
    text = CLOSE.summary(
        [
            CLOSE.Result(5, "closed"),
            CLOSE.Result(6, "skipped", "already closed"),
            CLOSE.Result(7, "failed", "gh: Bad Gateway (HTTP 502)"),
        ]
    )
    assert "Closed: #5" in text
    assert "#6 (already closed)" in text
    assert "#7" in text
    assert "Bad Gateway" in text
    assert "close" in text.split("#7")[0].lower()  # the owner is told to close it by hand


def test_the_summary_of_a_promotion_that_names_no_issue_says_so() -> None:
    assert "no issue" in CLOSE.summary([]).lower()


# ---- the whole step --------------------------------------------------------------------------


def run_main(monkeypatch, tmp_path: Path, gh, log: str | Exception) -> tuple[str, list]:
    asked: list[tuple[str, ...]] = []

    def git(*args: str) -> str:
        asked.append(args)
        if isinstance(log, Exception):
            raise log
        return log

    out = tmp_path / "summary.md"
    monkeypatch.setenv("REPO", "o/r")
    monkeypatch.setenv("FROM", A)
    monkeypatch.setenv("SHA", C)
    monkeypatch.setenv("RUN_URL", "https://x/run/1")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(out))
    CLOSE.main(run=gh, git=git)
    return out.read_text(encoding="utf-8"), asked


def test_the_step_reads_the_commits_between_the_old_and_the_new_main(
    monkeypatch, tmp_path: Path
) -> None:
    gh = Gh({5: {"state": "open"}, 6: {"state": "closed"}})
    log = f"{B}\none (#5)\n\nCloses #5\n\x00{C}\ntwo\n\nCloses #6\nCloses #77\n\x00"
    text, asked = run_main(monkeypatch, tmp_path, gh, log)
    (args,) = asked
    assert args[0] == "log"
    assert f"{A}..{C}" in args
    assert [call[2] for call in gh.closed()] == ["5"]
    assert "Closed: #5" in text
    assert "#6 (already closed)" in text
    assert "#77 (no such issue)" in text


def test_the_step_never_fails_whatever_goes_wrong(monkeypatch, tmp_path: Path) -> None:
    """main has moved by the time it runs: nothing here may read as a failed promotion."""
    text, _ = run_main(monkeypatch, tmp_path, Gh({}), RuntimeError("git: bad revision"))
    assert "git: bad revision" in text
    gh = Gh({5: {"state": "open"}}, broken=("api", "issue"))
    text, _ = run_main(monkeypatch, tmp_path, gh, f"{B}\none\n\nCloses #5\n\x00")
    assert "#5" in text
    assert "Service Unavailable" in text


def test_the_step_works_without_a_summary_file(monkeypatch, capsys) -> None:
    monkeypatch.setenv("REPO", "o/r")
    monkeypatch.setenv("FROM", A)
    monkeypatch.setenv("SHA", C)
    monkeypatch.setenv("RUN_URL", "u")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    CLOSE.main(run=Gh({}), git=lambda *args: "")
    assert "no issue" in capsys.readouterr().out.lower()
