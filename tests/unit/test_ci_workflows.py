"""The CI workflows' promises that a reader of the YAML can miss (#360, D-620): labels start
no CI run (one would cancel the run of the same commit), `ci:full` starts a run by hand with
the least permission, and "CI passed" stays strict, so no cancelled, skipped or failed job
ever leaves the required check green or skipped."""

from __future__ import annotations

import ast
import fnmatch
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
CI = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
LABEL = (WORKFLOWS / "ci-full-label.yml").read_text(encoding="utf-8")
NIGHTLY = (WORKFLOWS / "nightly.yml").read_text(encoding="utf-8")


def block(text: str, header: str) -> str:
    """The lines under `header` (a line of the file) up to the next line indented as
    little or less."""
    lines = text.splitlines()
    start = lines.index(header)
    indent = len(header) - len(header.lstrip())
    out = []
    for line in lines[start + 1 :]:
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break
        out.append(line)
    return "\n".join(out)


def test_the_whitespace_hooks_leave_the_golden_files_and_the_corpus_alone() -> None:
    """#176: both are stored byte for byte; a hook that strips a trailing space or adds a
    last newline changes a golden file silently, and its snapshot tests then fail.
    pre-commit matches `exclude` with re.search against each file's path."""
    config = (ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    kept = [
        p.relative_to(ROOT).as_posix()
        for p in sorted((ROOT / "tests").rglob("*"))
        if p.is_file() and ("__snapshots__" in p.parts or "corpus" in p.parts)
    ]
    assert any("__snapshots__" in p for p in kept)
    assert any(p.startswith("tests/corpus/") for p in kept)
    for hook in ("end-of-file-fixer", "trailing-whitespace"):
        found = re.search(rf"^      - id: {hook}\n        exclude: (.+)$", config, re.M)
        assert found, hook
        exclude = re.compile(found[1].strip())
        assert [p for p in kept if not exclude.search(p)] == [], hook
        for checked in ("tests/unit/test_ci_workflows.py", "src/sci2audio/cli.py", "README.md"):
            assert not exclude.search(checked), (hook, checked)


def test_ci_passed_needs_the_type_check() -> None:
    """#1104: src/ has no type errors since #1100-#1103, so a PR that adds one cannot
    merge. "CI passed" skips a job named "reported only", so the name no longer says so."""
    job = block(CI, "  types:")
    assert "    name: types (pyright)" in job
    assert "reported only" not in job
    assert "uv run --no-sync pyright > pyright.txt || status=$?" in job
    assert 'exit "$status"' in job


def test_ci_runs_on_no_label() -> None:
    trigger = block(CI, "  pull_request:")
    assert re.search(r"^\s+types: \[opened, synchronize, reopened\]$", trigger, re.M), trigger
    assert "labeled" not in block(CI, "on:")


def test_ci_passed_fails_on_any_job_that_did_not_succeed() -> None:
    job = block(CI, "  ci-passed:")
    assert "    name: CI passed" in job  # the ruleset's required check: never renamed
    # the job's own condition, at the job's indent: a step's "if: always()" does not count
    # (#364); it reports in a cancelled run too, never skipped
    assert re.search(r"^    if: always\(\)$", job, re.M), job
    assert "needs: [lint, licences, security, types, tests, browser, web-paths]" in job
    for result in ("failure", "cancelled", "skipped"):
        assert f"contains(needs.*.result, '{result}')" in job


FULL = (
    "github.event_name != 'pull_request' || "
    "contains(github.event.pull_request.labels.*.name, 'ci:full')"
)
FAST = "not slow and not benchmark and not browser"


def legs() -> tuple[list[dict], list[dict]]:
    """The legs of the job `tests`: of a full run (push to main and release/*, by hand,
    `ci:full`) and of a PR without `ci:full`."""
    tests = block(CI, "  tests:")
    include = re.search(
        r"^        include: \$\{\{ fromJSON\(\((.+)\) && '([^']+)' \|\| '([^']+)'\) \}\}$",
        tests,
        re.M,
    )
    assert include, tests
    assert include[1] == FULL
    return json.loads(include[2]), json.loads(include[3])


def leg_name(leg: dict) -> str:
    """The job name a leg gets from `name:` below, checked against the literal names."""
    shard = f", {leg['shard']}/3" if "shard" in leg else ""
    python = f", py{leg['python']}" if "python" in leg else ""
    return f"tests ({leg['os']}{shard}{python})"


def test_a_pr_runs_the_linux_fast_suite_in_three_shards() -> None:
    """#1132: the Linux fast suite no longer sets the length of a PR's run. Same job id, so
    "CI passed" needs every shard; the shard script decides the tests."""
    tests = block(CI, "  tests:")
    assert (
        "    name: tests (${{ matrix.os }}"
        "${{ matrix.shard && format(', {0}/3', matrix.shard) || '' }}"
        "${{ matrix.python && format(', py{0}', matrix.python) || '' }})"
    ) in tests
    assert "fail-fast: false" in tests
    _, pr = legs()
    assert [leg_name(leg) for leg in pr] == [
        "tests (ubuntu-latest, 1/3)",
        "tests (ubuntu-latest, 2/3)",
        "tests (ubuntu-latest, 3/3)",
    ]
    shard = block(tests, "      - name: The fast tests of this shard")
    assert re.search(r"^        if: matrix\.shard$", shard, re.M), shard
    assert f'shard.py "{FAST}" "$SHARD" 3 "$RUNNER_TEMP/shard.txt"' in shard
    assert "HYPOTHESIS_PROFILE: ci" in shard  # collected as it is run
    fast = block(tests, "      - name: Fast tests (unit, property-based, golden files)")
    assert f'uv run pytest -m "{FAST}" -n auto --durations=25 "$@"' in fast
    # only a shard leg reads the file; macOS, Windows and 3.13 run the suite whole
    assert 'if [ -n "$SHARD" ]; then set -- "@$RUNNER_TEMP/shard.txt"' in fast
    assert "HYPOTHESIS_PROFILE: ci" in fast
    # the first shard and the whole-suite legs of 3.12: once per system, never on 3.13
    smoke = block(tests, "      - name: Smoke test (sci2audio script on a corpus PDF)")
    assert "        if: matrix.shard == 1 || (!matrix.shard && !matrix.python)" in smoke


def test_only_the_linux_shards_hold_a_fast_test_to_its_time_limit() -> None:
    """#1020: the limit in tests.md was measured on the Linux shards; the whole-suite legs
    (macOS, Windows, 3.13) and the nightly run slower and would fail tests that are fine."""
    fast = block(
        block(CI, "  tests:"), "      - name: Fast tests (unit, property-based, golden files)"
    )
    assert 'if [ -n "$SHARD" ]; then set -- "$@" --time-limit .claude/rules/tests.md; fi' in fast
    assert fast.count("--time-limit") == 1
    assert "--time-limit" not in NIGHTLY


def test_a_full_run_keeps_macos_and_windows_whole_and_adds_python_3_13() -> None:
    """D-580 and #69: "tests (macos-latest)" and "tests (windows-latest)" keep their names
    and the whole fast suite. #1132 moves Python 3.13 (#792) off ordinary PRs to where a
    break is still caught before a release: pushes to main and release/*, by hand, `ci:full`."""
    full, pr = legs()
    assert full[: len(pr)] == pr  # Linux 3.12 in the same three shards
    assert [leg_name(leg) for leg in full[len(pr) :]] == [
        "tests (macos-latest)",
        "tests (windows-latest)",
        "tests (ubuntu-latest, py3.13)",
    ]
    tests = block(CI, "  tests:")
    # UV_PYTHON wins over .python-version for uv sync and uv run; unset on the other legs
    assert "          python-version: ${{ matrix.python }}" in tests
    version = block(tests, "      - name: The tests run on Python 3.13")
    assert "        if: matrix.python == '3.13'" in version
    # should a later change let .python-version win, the leg would test 3.12 twice unseen
    assert "sys.version_info[:2] == (3, 13)" in version


def test_python_3_13_is_no_need_of_ci_passed_where_it_does_not_run() -> None:
    """A leg of `tests` exists only where it runs, so "CI passed" waits for it there and
    never meets it skipped; a job of its own would read skipped on every ordinary PR."""
    assert "tests-py313" not in CI
    full, pr = legs()
    assert not [leg for leg in pr if "python" in leg]
    assert [leg for leg in full if "python" in leg] == [{"os": "ubuntu-latest", "python": "3.13"}]


def test_the_nightly_runs_the_fast_suite_on_python_3_13() -> None:
    """#1138: a 3.13-only break that comes in on a quiet day (a dependency moving on) waits
    for no push or `ci:full` run. The job runs as CI's 3.13 leg does, whole, and fails should
    .python-version ever win over the 3.13 it asks for."""
    job = block(NIGHTLY, "  fast-py313:")
    assert "    name: fast tests (ubuntu-latest, py3.13)" in job
    assert "    runs-on: ubuntu-latest" in job
    assert '          python-version: "3.13"' in job
    assert "          cache-suffix: py3.13" in job
    version = block(job, "      - name: The tests run on Python 3.13")
    assert "sys.version_info[:2] == (3, 13)" in version
    fast = block(job, "      - name: Fast tests on Python 3.13")
    assert f'uv run pytest -m "{FAST}" -n auto --durations=25' in fast
    assert "@" not in fast  # whole, never a shard: nobody waits on it at night
    assert "HYPOTHESIS_PROFILE: ci" in fast
    switch = r"^    if: github\.event_name != 'workflow_dispatch' \|\| inputs\.py313$"
    assert re.search(switch, job, re.M), job
    assert "      py313:" in block(NIGHTLY, "on:")


def test_the_nightly_runs_the_plugin_guard_tests_on_python_3_14() -> None:
    """#1428: the plugin guard leans on how CPython's garbage collector counts and frees,
    `requires-python` allows 3.14, and no other job runs 3.14; its isolation tests are the
    proof, run there every night and by hand behind their own switch."""
    job = block(NIGHTLY, "  plugin-guard-py314:")
    assert "    name: plugin guard (ubuntu-latest, py3.14)" in job
    assert "    runs-on: ubuntu-latest" in job
    assert '          python-version: "3.14"' in job
    assert "          cache-suffix: py3.14" in job
    version = block(job, "      - name: The tests run on Python 3.14")
    assert "sys.version_info[:2] == (3, 14)" in version
    guard = block(job, "      - name: The plugin guard's tests on Python 3.14")
    assert "uv run pytest tests/unit/test_textprep_plugin_isolation.py" in guard
    switch = r"^    if: github\.event_name != 'workflow_dispatch' \|\| inputs\.py314$"
    assert re.search(switch, job, re.M), job
    assert "      py314:" in block(NIGHTLY, "on:")


def test_the_nightly_lets_a_new_installation_speak() -> None:
    """#3004: every other job tests the versions of uv.lock, and a new installation gets the
    newest its bounds allow, so torch 2.16 broke its English voice unseen. The cache is only
    read: this job fetches no whisper model, and what it saved would stay without one."""
    job = block(NIGHTLY, "  fresh-install:")
    assert "    runs-on: ubuntu-latest" in job
    code = code_of(job)
    assert "uv sync" not in code
    assert "uv run" not in code
    assert "uv tool install --python" in code
    assert "enable-cache: false" in code
    assert "actions/cache/restore@" in code
    keys = re.findall(r"^\s+key: (test-models-.*)$", NIGHTLY, re.M)
    assert len(keys) == 3, keys  # the slow tests', the benchmarks' and this job's
    assert len(set(keys)) == 1, keys
    for note in ("sci2audio-sample-note", "sci2audio-beispiel-notiz"):
        assert note in code
        assert (ROOT / "tests" / "corpus" / "markdown" / f"{note}.md").is_file()
    switch = r"^    if: github\.event_name != 'workflow_dispatch' \|\| inputs\.install$"
    assert re.search(switch, job, re.M), job
    assert "      install:" in block(NIGHTLY, "on:")


def load_ci_passed():
    path = ROOT / ".github" / "scripts" / "ci_passed.py"
    spec = importlib.util.spec_from_file_location("sci2audio_ci_passed", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def job(name: str, status: str = "completed", conclusion: str | None = "success") -> dict:
    return {"name": name, "status": status, "conclusion": conclusion}


def test_ci_passed_reads_every_job_of_its_run_back() -> None:
    """#548: needs.tests.result read success while the macOS leg was cancelled, so the
    required check also reads every job of its run, each matrix leg on its own."""
    steps = block(CI, "  ci-passed:")
    permissions = block(steps, "    permissions:").strip().splitlines()
    assert [line.split("#")[0].strip() for line in permissions] == [
        "contents: read",
        "actions: read",
    ]
    assert "run: python3 .github/scripts/ci_passed.py" in steps
    assert "GH_TOKEN: ${{ github.token }}" in steps
    assert "RUN_ID: ${{ github.run_id }}" in steps


def run_ci_passed(monkeypatch: pytest.MonkeyPatch, *answers: list[dict]) -> list[float]:
    module = load_ci_passed()
    monkeypatch.setenv("REPO", "owner/repo")
    monkeypatch.setenv("RUN_ID", "7")
    calls = iter(answers)
    waits: list[float] = []
    module.main(get=lambda repo, run_id: next(calls), wait=waits.append)
    return waits


def test_ci_passed_passes_when_every_job_succeeded(monkeypatch: pytest.MonkeyPatch) -> None:
    jobs = [
        job("lint and layers"),
        job("tests (ubuntu-latest)"),
        job("CI passed", "in_progress", None),
    ]
    assert run_ci_passed(monkeypatch, jobs) == []


@pytest.mark.parametrize(
    "leg",
    [
        job("tests (macos-latest)", conclusion="cancelled"),  # no runner in time (#548)
        job("browser (Linux, Chromium, 2/3)", conclusion="failure"),
        job("tests (ubuntu-latest, 3/3)", conclusion="failure"),  # one fast-suite shard
        job("tests (windows-latest)", conclusion="skipped"),
        job("tests (macos-latest)", "queued", None),
    ],
)
def test_ci_passed_fails_on_one_leg_that_did_not_succeed(
    monkeypatch: pytest.MonkeyPatch, leg: dict
) -> None:
    jobs = [job("tests (ubuntu-latest)"), leg, job("CI passed", "in_progress", None)]
    with pytest.raises(SystemExit, match=re.escape(str(leg["name"]))):
        run_ci_passed(monkeypatch, *[jobs] * 3)


def test_ci_passed_waits_for_a_job_that_is_still_ending(monkeypatch: pytest.MonkeyPatch) -> None:
    ending = [job("tests (ubuntu-latest)", "in_progress", None)]
    done = [job("tests (ubuntu-latest)")]
    assert run_ci_passed(monkeypatch, ending, done) == [10]


def test_ci_passed_fails_when_it_finds_no_other_job(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(SystemExit, match="no job of run 7"):
        run_ci_passed(monkeypatch, [job("CI passed", "in_progress", None)])


def test_the_pr_browser_tests_run_in_three_shards_that_all_must_pass() -> None:
    """D-759 item 3, three shards since #1132 (two had become the slowest job): same job
    id, so "CI passed" needs every shard; the shard script decides the tests, so a new
    browser test file needs no workflow change."""
    browser = block(CI, "  browser:")
    assert "    name: browser (Linux, Chromium, ${{ matrix.shard }}/3)" in browser
    assert not re.search(r"^    if:", browser, re.M), browser  # on every PR
    assert "fail-fast: false" in browser
    assert "shard: [1, 2, 3]" in browser
    assert 'shard.py browser "$SHARD" 3 "$RUNNER_TEMP/shard.txt" --browser chromium' in browser
    assert '"@$RUNNER_TEMP/shard.txt"' in browser


def test_firefox_webkit_and_the_nightly_keep_two_browser_shards() -> None:
    """#1132 changes Chromium on PRs only; Firefox and WebKit stay as D-759 left them."""
    reported = block(CI, "  browser-reported:")
    assert "    name: browser (Linux, ${{ matrix.browser }}, ${{ matrix.shard }}/2, " in reported
    assert "shard: [1, 2]" in reported
    command = 'shard.py browser "$SHARD" 2 "$RUNNER_TEMP/shard.txt" --browser "$BROWSER"'
    assert command in reported
    nightly = block(NIGHTLY, "  browsers:")
    assert "shard: [1, 2]" in nightly
    assert command in nightly


@pytest.mark.parametrize(
    "leg",
    [
        job("browser (Linux, webkit, 1/2, reported only)", conclusion="failure"),
        job("browser (Linux, firefox, 2/2, reported only)", "in_progress", None),
        job("browser (Linux, ${{ matrix.browser }}, reported only)", conclusion="skipped"),
    ],
)
def test_ci_passed_does_not_wait_for_a_reported_only_job(
    monkeypatch: pytest.MonkeyPatch, leg: dict
) -> None:
    jobs = [job("tests (ubuntu-latest)"), leg, job("CI passed", "in_progress", None)]
    assert run_ci_passed(monkeypatch, jobs) == []


def test_ci_passed_knows_its_jobs_when_the_integration_workflow_calls_ci(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """docs/adr/0001: GitHub then lists each job as "full run / job", itself included, beside
    the caller and the jobs that only start once "CI passed" has ended."""
    jobs = [
        job("full run / tests (ubuntu-latest, 1/3)"),
        job("full run / CI passed", "in_progress", None),
        job("full run", "in_progress", None),
        job("report", "queued", None),
        job("promote", "queued", None),
    ]
    assert run_ci_passed(monkeypatch, jobs) == []
    red = [job("full run / tests (macos-latest)", conclusion="cancelled"), *jobs[1:]]
    with pytest.raises(SystemExit, match="macos-latest"):
        run_ci_passed(monkeypatch, *[red] * 3)


WEB = [
    "src/sci2audio/web/static/app.js",
    "src/sci2audio/app/window.py",
    "tests/browser/test_flow.py",
]
NOT_WEB = ["src/sci2audio/textprep/links.py", "tests/unit/test_web_design.py", "docs/web.md"]


def test_firefox_and_webkit_run_on_a_pr_that_changes_a_web_path_reported_only() -> None:
    """D-759 item 4: Firefox and WebKit on Linux run in PR CI when the PR changes the web
    interface, the app window or the browser tests; reported only until #437 closes."""
    paths = block(CI, "  web-paths:")
    assert "pull-requests: read" in paths
    pattern = re.search(r"grep -E '([^']+)' files\.txt", paths)
    assert pattern, paths
    assert all(re.search(pattern[1], path) for path in WEB)
    assert not any(re.search(pattern[1], path) for path in NOT_WEB)
    assert ".previous_filename // empty" in paths  # a file moved out of a web path counts
    reported = block(CI, "  browser-reported:")
    name = re.search(r"^    name: (.+)$", reported, re.M)
    assert name, reported
    assert load_ci_passed().REPORTED in name[1]  # so "CI passed" does not wait for it
    assert "if: needs.web-paths.outputs.web == 'true'" in reported
    assert "browser: [firefox, webkit]" in reported
    assert "fail-fast: false" in reported
    assert "browser-reported" not in block(CI, "  ci-passed:")


def test_only_the_ci_full_label_of_this_repository_starts_a_run() -> None:
    assert re.search(r"^  pull_request:\n    types: \[labeled\]$", LABEL, re.M)
    assert re.search(r"^permissions: \{\}$", LABEL, re.M)  # nothing by default
    job = block(LABEL, "  dispatch:")
    condition = re.search(r"^    if: (.+)$", job, re.M)
    assert condition is not None
    assert condition[1] == (
        "github.event.label.name == 'ci:full' && "
        "github.event.pull_request.head.repo.full_name == github.repository"
    )
    permissions = block(job, "    permissions:").strip().splitlines()
    assert [line.split("#")[0].strip() for line in permissions] == ["actions: write"]


def test_the_run_by_hand_is_of_ci_on_the_prs_branch_without_template_injection() -> None:
    job = block(LABEL, "  dispatch:")
    assert 'gh workflow run ci.yml --repo "$REPO" --ref "$BRANCH"' in job
    assert "BRANCH: ${{ github.event.pull_request.head.ref }}" in job
    script = block(job, "        run: |")
    assert "${{" not in script  # every value comes in through the environment
    assert "actions/checkout" not in LABEL  # it reads no code of the PR


def test_a_run_by_hand_tests_all_three_systems_and_is_never_cancelled() -> None:
    assert "  workflow_dispatch:" in block(CI, "on:")
    assert "github.event_name != 'pull_request' ||" in CI  # the matrix: all three
    concurrency = block(CI, "concurrency:")
    assert "github.event.pull_request.number || github.run_id" in concurrency
    assert "cancel-in-progress: ${{ github.event_name == 'pull_request' }}" in concurrency


def test_the_labeler_runs_on_pull_request_and_again_on_every_push() -> None:
    """#1637: GitHub starts no `pull_request_target` run on a public repository without a
    policy exception, so the labeler never started. A push can add a critical path to a PR
    that had none, so the label has to follow it."""
    labeler = (WORKFLOWS / "labeler.yml").read_text(encoding="utf-8")
    assert "pull_request_target" not in code_of(labeler)
    assert code_of(block(labeler, "on:")) == (
        "pull_request:\ntypes: [opened, synchronize, reopened]"
    )


def test_the_labeler_writes_labels_only_and_reads_no_code_of_the_pr() -> None:
    """#1637: its rights are those it had under `pull_request_target`, now on the one job.
    A fork's token cannot write a label whatever is asked for here, so the job is skipped
    there rather than left to fail."""
    labeler = (WORKFLOWS / "labeler.yml").read_text(encoding="utf-8")
    assert re.search(r"^permissions: \{\}$", labeler, re.M), labeler
    job = block(labeler, "  label:")
    permissions = block(job, "    permissions:").strip().splitlines()
    assert sorted(line.split("#")[0].strip() for line in permissions) == [
        "contents: read",
        "pull-requests: write",
    ]
    condition = re.search(r"^    if: (.+)$", job, re.M)
    assert condition is not None
    assert condition[1] == "github.event.pull_request.head.repo.full_name == github.repository"
    # the path rules come over the API, so nothing of the PR is checked out or run
    uses = re.findall(r"^\s+- uses: (.+)$", labeler, re.M)
    assert len(uses) == 1, uses
    assert re.fullmatch(r"actions/labeler@[0-9a-f]{40} # v\d+(\.\d+)*", uses[0]), uses
    assert "run:" not in job


SCREENS = (WORKFLOWS / "ui-screens.yml").read_text(encoding="utf-8")


def test_only_the_ui_screens_label_of_this_repository_renders_the_pages() -> None:
    # #386 (D-627): a label-triggered workflow, run once on the PR's head, reading only
    assert re.search(r"^on:\n  pull_request:\n    types: \[labeled\]\n\n", SCREENS, re.M)
    assert re.search(r"^permissions: \{\}$", SCREENS, re.M)
    job = block(SCREENS, "  screens:")
    condition = re.search(r"^    if: (.+)$", job, re.M)
    assert condition is not None
    assert condition[1] == (
        "github.event.label.name == 'ui:screens' && "
        "github.event.pull_request.head.repo.full_name == github.repository"
    )
    permissions = block(job, "    permissions:").strip().splitlines()
    assert [line.split("#")[0].strip() for line in permissions] == ["contents: read"]
    assert "ref: ${{ github.event.pull_request.head.sha }}" in job
    assert "persist-credentials: false" in job
    assert "name: screens-${{ github.event.pull_request.head.sha }}" in job


def test_the_screens_workflow_runs_no_value_into_a_script() -> None:
    job = block(SCREENS, "  screens:")
    for match in re.finditer(r"^        run: \|\n((?:          .*\n|\n)*)", job + "\n", re.M):
        assert "${{" not in match[1]
    one_line = re.findall(r"^ +(?:- )?run: (?![|>])(.+)$", job, re.M)
    assert one_line  # `- run: uv sync --locked`: the pattern finds one-line steps
    for command in one_line:
        assert "${{" not in command, command
    assert "tests/browser/test_screens.py" in job


def reads_profile(tree: ast.AST) -> bool:
    """Whether `tree` reads the environment variable HYPOTHESIS_PROFILE (os.environ.get,
    os.getenv or os.environ[...]), not merely names it."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and ast.unparse(node.func) in ("os.environ.get", "os.getenv"):
            key = node.args[0] if node.args else None
        elif isinstance(node, ast.Subscript) and ast.unparse(node.value) == "os.environ":
            key = node.slice
        else:
            continue
        if isinstance(key, ast.Constant) and key.value == "HYPOTHESIS_PROFILE":
            return True
    return False


def profile_readers() -> set[tuple[str, str]]:
    """(file, test function) of every test that reads HYPOTHESIS_PROFILE, directly or through
    a module-level name assigned from it (in its body or its decorators)."""
    readers = set()
    for path in sorted((ROOT / "tests").rglob("test_*.py")):
        source = path.read_text(encoding="utf-8")
        if "HYPOTHESIS_PROFILE" not in source:
            continue
        tree = ast.parse(source)
        derived = set()
        for node in tree.body:
            assigned = isinstance(node, ast.Assign | ast.AnnAssign) and node.value is not None
            if assigned and reads_profile(node.value):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                derived |= {t.id for t in targets if isinstance(t, ast.Name)}
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith(
                "test_"
            ):
                names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
                if reads_profile(node) or names & derived:
                    readers.add((path.relative_to(ROOT).as_posix(), node.name))
    return readers


def test_every_test_that_reads_the_nightly_profile_runs_in_the_nightly_property_job() -> None:
    """The nightly property job runs only the tests its -m expression selects (D-759), so a
    test that takes more inputs at night must be one of them (a Hypothesis test, or marked
    `deep`), or nothing runs it at its nightly size."""
    job = block(NIGHTLY, "  property-deep:")
    expression = re.search(r'uv run pytest -m "([^"]+)"', job)
    assert expression, job
    assert "HYPOTHESIS_PROFILE: nightly" in job
    readers = profile_readers()
    assert len(readers) >= 3, readers  # the two token-soup fuzzes and the Schemathesis test
    files = sorted({file for file, _ in readers})
    command = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"]
    listing = subprocess.run(
        [*command, "-m", expression.group(1), *files],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    selected = {
        (line.split("::")[0], line.split("::")[-1].split("[")[0])
        for line in listing.splitlines()
        if "::" in line
    }
    assert readers <= selected, sorted(readers - selected)


def own_checkout(root: Path) -> bool:
    """Whether `root` is the top of a git checkout, not a folder inside another one."""
    git = shutil.which("git")
    assert git is not None
    top = subprocess.run(
        [git, "rev-parse", "--show-toplevel"], cwd=root, capture_output=True, text=True
    )
    return top.returncode == 0 and Path(top.stdout.strip()).resolve() == root.resolve()


def tracked_files(*folders: str) -> list[str]:
    if not own_checkout(ROOT):
        pytest.skip("not a git checkout of its own (mutmut's copy of the tree, #1093)")
    git = shutil.which("git")
    assert git is not None
    listing = subprocess.run(
        [git, "ls-files", "--", *folders],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return listing.splitlines()


def codeql_ignored() -> list[str]:
    config = (ROOT / ".github" / "codeql" / "codeql-config.yml").read_text(encoding="utf-8")
    return [line.strip()[2:] for line in block(config, "paths-ignore:").splitlines()]


def code_of(text: str) -> str:
    kept = [line.strip() for line in text.splitlines() if not line.strip().startswith("#")]
    return "\n".join(kept).strip()


def test_codeql_scans_the_languages_of_the_default_setup_with_the_config_file() -> None:
    """#664: only advanced setup takes paths-ignore; the categories keep the default setup's
    names, so the alert history and its dismissals carry over."""
    codeql = (WORKFLOWS / "codeql.yml").read_text(encoding="utf-8")
    assert "        language: [actions, javascript-typescript, python]" in codeql
    assert "          build-mode: none" in codeql
    assert "          config-file: ./.github/codeql/codeql-config.yml" in codeql
    assert '          category: "/language:${{ matrix.language }}"' in codeql
    # main only moves by promotion (docs/adr/0001): the scan of each push there keeps the
    # default branch's alerts current, and PRs are scanned where they go
    assert code_of(block(codeql, "  push:")) == "branches: [main, integration]"
    assert block(codeql, "  pull_request:").strip() == "branches: [integration]"
    assert "schedule:" in block(codeql, "on:")


def test_codeql_runs_with_the_least_permission_and_pinned_actions() -> None:
    codeql = (WORKFLOWS / "codeql.yml").read_text(encoding="utf-8")
    assert re.search(r"^permissions: \{\}$", codeql, re.M), codeql
    job = block(codeql, "  analyze:")
    permissions = block(job, "    permissions:").strip().splitlines()
    assert sorted(line.strip() for line in permissions) == [
        "contents: read",
        "security-events: write",
    ]
    # the version comment is Dependabot's to rewrite, so only its shape is checked
    uses = re.findall(r"^\s+- uses: (.+)$", codeql, re.M)
    assert len(uses) == 3, uses
    assert all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40} # v\d+(\.\d+)*", u) for u in uses), uses
    checkout = next(u for u in uses if u.startswith("actions/checkout@"))
    assert "persist-credentials: false" in block(job, f"      - uses: {checkout}")


def test_codeql_ignores_the_prototype_and_the_archive_and_nothing_that_ships_or_runs() -> None:
    """The prototype and the archived KB in governance/ neither ship nor run."""
    ignored = codeql_ignored()
    assert ignored == ["docs/design/prototype/**", "governance/**"]
    prefixes = tuple(glob.removesuffix("**") for glob in ignored)
    assert tracked_files("docs/design/prototype", "governance")
    scanned = tracked_files("src", ".github")
    assert scanned
    assert not [p for p in scanned if p.startswith(prefixes)]


def shard_script():  # type: ignore[no-untyped-def]
    """`.github/scripts/shard.py`, imported as a module."""
    script = ROOT / ".github" / "scripts" / "shard.py"
    spec = importlib.util.spec_from_file_location("sci2audio_shard", script)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_one_shard_script_serves_the_browser_jobs_and_the_fast_suite() -> None:
    """#1132: one way to shard, so no job keeps an older copy of its rules (#698)."""
    assert not (ROOT / ".github" / "scripts" / "browser_shard.py").exists()
    for text in (CI, NIGHTLY):
        assert "browser_shard.py" not in text


def test_the_quarantine_summary_names_the_next_release_not_a_past_one() -> None:
    """#817: v1.0 shipped and #80 is closed; a quarantined test is fixed before the next
    release (D-739), in the job summary as in the banner pytest prints."""
    lint = block(CI, "  lint:")
    step = block(lint, "      - name: Quarantined tests (listed in the job summary)")
    assert "before the next release" in step
    assert "v1.0" not in step
    assert "#80" not in step


def test_the_quarantine_summary_collects_the_tests_of_every_browser() -> None:
    """A test quarantined in Firefox or WebKit only is collected only with that browser;
    without it the summary said "none" while four were quarantined (#1241)."""
    lint = block(CI, "  lint:")
    step = block(lint, "      - name: Quarantined tests (listed in the job summary)")
    collect = next(line for line in step.splitlines() if "--collect-only" in line)
    nightly = re.search(r"browser: \[(.*)\]", NIGHTLY)
    assert nightly is not None
    for browser in nightly[1].split(", "):  # every browser the nightly runs
        assert f"--browser {browser}" in collect, collect


def test_the_quarantined_markers_help_names_the_next_release() -> None:
    """`pytest --markers` says what the banner and the job summary say (#817, #1257)."""
    pytest_options = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    markers = pytest_options["tool"]["pytest"]["ini_options"]["markers"]
    quarantined = next(m for m in markers if m.startswith("quarantined("))
    assert "fixed before the next release (D-739)" in quarantined
    assert "v1.0" not in quarantined


def test_the_shard_reads_only_test_ids_not_the_quarantine_banner() -> None:
    """The quarantine banner names a test with "::" too; read as a test it made the shard's
    argument file hold "#697 tests/..." and pytest exit 4 with no test run (#698)."""
    listing = "\n".join(
        [
            "1 quarantined test(s), each to be fixed before the next release (D-374, D-739):",
            "  #697 tests/browser/test_flow.py::test_resume[firefox]",
            "tests/browser/test_flow.py::test_open[firefox]",
            "tests/browser/test_flow.py::test_resume[firefox]",
            "tests/browser/test_axe.py::test_start_page[firefox]",
            "",
            "3 tests collected in 0.42s",
        ]
    )
    assert shard_script().test_ids(listing) == [
        "tests/browser/test_flow.py::test_open[firefox]",
        "tests/browser/test_flow.py::test_resume[firefox]",
        "tests/browser/test_axe.py::test_start_page[firefox]",
    ]


SLOW_FILE = [f"tests/unit/test_slow.py::test_case[{n}]" for n in range(6)]
TESTS = ["tests/unit/test_a.py::test_one", *SLOW_FILE, "tests/unit/test_z.py::test_last"]


def test_a_files_tests_are_spread_over_the_shards() -> None:
    """Every third test from the shard's number on, so one slow file never fills one shard."""
    shards = [shard_script().shard(TESTS, number, 3) for number in (1, 2, 3)]
    assert shards == [
        [TESTS[0], SLOW_FILE[2], SLOW_FILE[5]],
        [SLOW_FILE[0], SLOW_FILE[3], TESTS[-1]],
        [SLOW_FILE[1], SLOW_FILE[4]],
    ]
    assert all(len(set(SLOW_FILE) & set(tests)) == 2 for tests in shards)


@pytest.mark.parametrize("total", [1, 2, 3, 4])
def test_the_shards_together_hold_every_collected_test_exactly_once(total: int) -> None:
    shards = [shard_script().shard(TESTS, number, total) for number in range(1, total + 1)]
    together = [test for tests in shards for test in tests]
    assert sorted(together) == sorted(TESTS)


def test_an_empty_shard_fails_with_a_clear_message() -> None:
    with pytest.raises(SystemExit, match=r"^shard 3 of 3 has no tests \(2 collected\)$"):
        shard_script().shard(TESTS[:2], 3, 3)


@pytest.mark.parametrize("number", [0, 4])
def test_a_shard_number_out_of_range_fails(number: int) -> None:
    with pytest.raises(SystemExit, match=f"^shard {number} is not between 1 and 3$"):
        shard_script().shard(TESTS, number, 3)


def test_the_shard_collects_with_the_marker_expression_and_writes_its_tests(
    tmp_path: Path,
) -> None:
    """The marker expression and any further pytest arguments (a browser) go to the
    collection; the shard's test ids go to the file `pytest @OUT` reads back."""
    calls: list[list[str]] = []

    def collect(args: list[str]) -> str:
        calls.append(args)
        return "\n".join(TESTS) + "\n\n8 tests collected in 0.1s\n"

    out = tmp_path / "shard.txt"
    shard_script().main("browser", 2, 3, out, ["--browser", "chromium"], collect=collect)
    assert calls == [["-m", "browser", "--browser", "chromium"]]
    assert out.read_text(encoding="utf-8").splitlines() == TESTS[1::3]


def test_the_shard_collects_tests_with_golden_files(tmp_path: Path) -> None:
    """A collection runs no test, so syrupy reads every snapshot as unused and fails it;
    the fast suite's shards collect golden-file tests (#1132), the browser ones never did."""
    out = tmp_path / "shard.txt"
    golden = "tests/unit/test_core_objects.py"
    shard_script().main(FAST, 1, 1, out, [golden])
    tests = out.read_text(encoding="utf-8").splitlines()
    assert tests
    assert all(test.startswith(f"{golden}::") for test in tests)


def test_a_collection_that_fails_prints_what_pytest_said(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A test file that fails to import fails the shard step with pytest's own words (the
    file and the error), not only a CalledProcessError (#1256).

    The conftest.py above the checkout stands in for the busy temporary folder of #1790:
    the collection reads nothing above the folder it runs in."""
    (tmp_path / "conftest.py").write_text(
        'raise RuntimeError("a folder above the checkout was read")\n', encoding="utf-8"
    )
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    broken = checkout / "test_zz_broken.py"
    broken.write_text("def test_x(:\n    pass\n", encoding="utf-8")
    # From the checkout, as CI runs the shard step: from the repository, on Windows
    # (repository on D:, temporary folder on C:) pytest would root at the repository and
    # collect every folder of C: down to the file, the temporary folder other processes
    # change all the time included (#1790).
    monkeypatch.chdir(checkout)
    with pytest.raises(SystemExit) as stopped:
        shard_script().collect_only(["-m", FAST, str(broken)])
    assert stopped.value.code != 0
    said = capsys.readouterr().err
    assert "test_zz_broken.py" in said
    assert "SyntaxError" in said


def pr_wait_script():  # type: ignore[no-untyped-def]
    """`.github/scripts/pr_wait.py`, imported as a module."""
    script = ROOT / ".github" / "scripts" / "pr_wait.py"
    spec = importlib.util.spec_from_file_location("sci2audio_pr_wait", script)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pr_run(conclusion: str = "success") -> dict:
    return {"run_started_at": "2026-12-05T10:00:00Z", "conclusion": conclusion}


def ended(name: str, at: str, conclusion: str = "success") -> dict:
    return {"name": name, "status": "completed", "conclusion": conclusion, "completed_at": at}


def test_the_wait_is_read_from_the_gates_pull_request_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#1464: since the cutover (ADR 0001) a PR into integration waits for the gate, not for
    CI, so the wait is read from the gate workflow's own pull-request runs."""
    script = pr_wait_script()
    asked: list[str] = []

    def gh(path: str) -> dict:
        asked.append(path)
        return {"workflow_runs": []}

    monkeypatch.setattr(script, "gh", gh)
    script.fetch_runs("owner/repo")
    assert len(asked) == 1
    assert asked[0].startswith("repos/owner/repo/actions/workflows/gate.yml/runs?")
    assert "event=pull_request" in asked[0]
    assert "status=completed" in asked[0]


def test_the_job_it_waits_for_is_the_gates_required_check() -> None:
    """The ruleset on integration requires the job "gate passed"; the wait is measured to
    the end of that job, so the name must be the gate's own."""
    gate = (WORKFLOWS / "gate.yml").read_text(encoding="utf-8")
    assert pr_wait_script().SELF == "gate passed"
    assert "    name: gate passed" in gate.splitlines()


def test_a_runs_wait_is_from_its_start_to_the_end_of_gate_passed() -> None:
    jobs = [
        ended("lint and layers", "2026-12-05T10:01:40Z"),
        ended("gate passed", "2026-12-05T10:02:30Z"),
        ended("types (pyright)", "2026-12-05T10:02:10Z"),
    ]
    assert pr_wait_script().minutes_to_gate_passed(pr_run(), jobs) == 2.5


@pytest.mark.parametrize(
    "jobs",
    [
        [ended("lint and layers", "2026-12-05T10:01:00Z")],  # no "gate passed" at all
        [ended("gate passed", "2026-12-05T10:02:00Z", "skipped")],
        [
            {
                "name": "gate passed",
                "status": "in_progress",
                "conclusion": None,
                "completed_at": None,
            }
        ],
        [ended("CI passed", "2026-12-05T10:05:00Z")],  # CI's check is not the gate's
    ],
)
def test_a_run_without_a_finished_gate_passed_is_left_out(jobs: list[dict]) -> None:
    assert pr_wait_script().minutes_to_gate_passed(pr_run(), jobs) is None


def test_a_run_cancelled_by_a_newer_push_is_left_out() -> None:
    """The job "gate passed" runs `if: always()`, so in a run a newer push cancelled it still
    ends, red, minutes later: that is the time to the next push, not a wait for the gate."""
    jobs = [ended("gate passed", "2026-12-05T10:02:00Z", "failure")]
    assert pr_wait_script().minutes_to_gate_passed(pr_run("cancelled"), jobs) is None


def test_a_red_gate_passed_still_counts_as_a_wait() -> None:
    jobs = [ended("gate passed", "2026-12-05T10:03:00Z", "failure")]
    assert pr_wait_script().minutes_to_gate_passed(pr_run(), jobs) == 3


def test_the_budget_judges_the_median_wait_not_one_slow_run() -> None:
    waits = [2.0] * 10 + [2.5] * 9 + [40.0]  # one runner that was slow to start
    assert pr_wait_script().verdict(waits) == (2.25, True)


@pytest.mark.parametrize(("median", "within"), [(3.0, True), (3.01, False)])
def test_a_median_above_3_minutes_fails_and_one_at_3_passes(median: float, within: bool) -> None:
    assert pr_wait_script().verdict([median - 1, median, median + 1]) == (median, within)


def run_pr_wait(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, waits: list[float | None]
) -> tuple[str, list[int]]:
    """Runs `main` on fake API answers, newest run first: a number is a run whose "gate
    passed" ended that many minutes after its start, None a run cancelled by a newer push.
    Returns the job summary and the runs whose jobs were read."""
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("REPO", "owner/repo")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    runs = [
        {**pr_run("cancelled" if minutes is None else "success"), "id": i}
        for i, minutes in enumerate(waits)
    ]
    read: list[int] = []

    def jobs(repo: str, run_id: int) -> list[dict]:
        assert repo == "owner/repo"
        read.append(run_id)
        minutes = waits[run_id]
        if minutes is None:
            return [ended("gate passed", "2026-12-05T10:01:00Z", "failure")]
        seconds = round(minutes * 60)
        return [ended("gate passed", f"2026-12-05T10:{seconds // 60:02d}:{seconds % 60:02d}Z")]

    try:
        pr_wait_script().main(runs=lambda repo: runs, jobs=jobs)
    finally:
        text = summary.read_text(encoding="utf-8") if summary.exists() else ""
    return text, read


def test_the_nightly_takes_the_median_of_the_last_20_runs_that_finished(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    waits: list[float | None] = [None, *[2.0] * 10, None, *[2.5] * 10, *[30.0] * 5]
    summary, read = run_pr_wait(monkeypatch, tmp_path, waits)
    assert read == list(range(22))  # no run older than the 20th that finished is read
    assert "median 2.25 min" in summary  # of the 20 newest that finished, not the 30s
    assert "20 runs" in summary
    assert "'gate passed'" in summary
    assert "budget 3 min" in summary


def test_with_fewer_than_20_runs_it_uses_those_there_are_and_says_how_many(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    summary, _ = run_pr_wait(monkeypatch, tmp_path, [1.0, None, 2.0, 3.0])
    assert "median 2.00 min" in summary
    assert "3 runs" in summary


def test_a_median_above_the_budget_fails_the_nightly_after_writing_the_summary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with pytest.raises(SystemExit, match=r"median wait 4\.00 min .* above the budget of 3 min"):
        run_pr_wait(monkeypatch, tmp_path, [4.0, 4.0, 3.0])
    assert "median 4.00 min" in (tmp_path / "summary.md").read_text(encoding="utf-8")


def test_no_finished_run_is_no_pass(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    no_run = "no pull-request run since 2026-11-30 21:15 UTC has a finished 'gate passed'"
    with pytest.raises(SystemExit, match=no_run):
        run_pr_wait(monkeypatch, tmp_path, [None, None])


def test_the_nightly_checks_the_pr_wait_with_read_rights_only() -> None:
    """#1133: the budget check reads this repository's gate runs and may write nothing, so a
    red budget is a person's call to act on, never a CI job opening issues itself."""
    job = block(NIGHTLY, "  pr-wait:")
    assert "name: pull-request wait (budget 3 min)" in job
    permissions = block(job, "    permissions:").strip().splitlines()
    assert [line.split("#")[0].strip() for line in permissions] == [
        "contents: read",
        "actions: read",
    ]
    assert "write" not in job
    assert "run: python3 .github/scripts/pr_wait.py" in job
    assert "GH_TOKEN: ${{ github.token }}" in job
    assert "REPO: ${{ github.repository }}" in job
    assert "persist-credentials: false" in job


def test_runs_from_before_the_gate_are_not_counted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """#1464: before the cutover (30 Nov 2026, 21:14:58 UTC) no PR waited for the gate; its
    earlier runs were the rehearsal's, and counted they would say nothing of a PR's wait."""
    monkeypatch.setenv("REPO", "owner/repo")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    runs = [
        {"id": 1, "run_started_at": "2026-12-05T10:00:00Z", "conclusion": "success"},
        {"id": 2, "run_started_at": "2026-11-30T21:15:53Z", "conclusion": "success"},
        {"id": 3, "run_started_at": "2026-11-30T17:54:42Z", "conclusion": "success"},
        {"id": 4, "run_started_at": "2026-11-30T16:11:39Z", "conclusion": "success"},
    ]
    ends = {1: "2026-12-05T10:02:00Z", 2: "2026-11-30T21:17:53Z", 3: "2026-11-30T18:04:42Z"}
    read: list[int] = []

    def jobs(repo: str, run_id: int) -> list[dict]:
        read.append(run_id)
        return [ended("gate passed", ends[run_id])]

    pr_wait_script().main(runs=lambda repo: runs, jobs=jobs)
    assert read == [1, 2]  # the runs are newest first, so the first older one ends the walk
    summary = (tmp_path / "summary.md").read_text(encoding="utf-8")
    assert "median 2.00 min" in summary
    assert "2 runs" in summary
    assert "since 2026-11-30 21:15 UTC" in summary


def mutation_script():  # type: ignore[no-untyped-def]
    """`.github/scripts/mutation.py`, imported as a module."""
    script = ROOT / ".github" / "scripts" / "mutation.py"
    spec = importlib.util.spec_from_file_location("sci2audio_mutation", script)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TWELVE_TESTS = " ".join(f"tests/unit/test_textprep_part_{n}.py" for n in range(12))
FOUR_GLOBS = " ".join(f"sci2audio.textprep.module_{n}*" for n in range(4))


def test_a_long_mutation_request_gets_a_short_key_that_names_only_that_request() -> None:
    """The concurrency group joined every glob and test path and grew past what GitHub
    accepts, so a dispatch with twelve test paths started no job (#1093)."""
    key = mutation_script().request_key
    long = key(FOUR_GLOBS, TWELVE_TESTS)
    assert re.fullmatch(r"[0-9a-f]{16}", long)
    assert key(FOUR_GLOBS, TWELVE_TESTS.replace(" ", "\n  ")) == long  # the same request
    assert key(FOUR_GLOBS, "tests/") != long
    assert key("sci2audio.textprep.links*", TWELVE_TESTS) != long
    assert key("a b", "c") != key("a", "b c")  # the lists are not run together


def test_the_mutation_plan_writes_the_request_key_beside_the_matrix(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("MUTANTS", FOUR_GLOBS)
    monkeypatch.setenv("TESTS", TWELVE_TESTS)
    monkeypatch.setenv("RUNNERS", "2")
    module = mutation_script()
    module.matrix()
    lines = dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines())
    assert json.loads(lines["matrix"]) == {"include": [{"slice": 1}, {"slice": 2}]}
    assert lines["key"] == module.request_key(FOUR_GLOBS, TWELVE_TESTS)


def test_a_repeated_mutation_request_waits_and_another_runs_beside_it() -> None:
    """D-580: the same request on the same branch waits for the first, slice by slice, and
    is never cancelled; the group holds only the short key, whatever the inputs' length."""
    mutation = (WORKFLOWS / "mutation.yml").read_text(encoding="utf-8")
    assert not re.search(r"^concurrency:", mutation, re.M)
    assert "key: ${{ steps.matrix.outputs.key }}" in block(mutation, "  plan:")
    job = block(mutation, "  mutmut:")
    assert [line.strip() for line in block(job, "    concurrency:").splitlines()] == [
        "group: mutation-${{ github.ref }}-${{ needs.plan.outputs.key }}-${{ matrix.slice }}",
        "cancel-in-progress: false",
    ]
    assert "inputs." not in block(job, "    concurrency:")


def test_each_mutmut_process_gets_a_share_of_the_runners_memory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """mutmut runs one mutant per CPU at once beside its own process (#1899): each gets an
    equal share, so mutants that never end cannot together take all of a runner's memory."""
    module = mutation_script()
    sizes = {"SC_PAGE_SIZE": 4096, "SC_PHYS_PAGES": 16 * 2**30 // 4096}
    monkeypatch.setattr(module.os, "sysconf", sizes.__getitem__, raising=False)  # Windows has none
    monkeypatch.setattr(module.os, "cpu_count", lambda: 4)
    assert module.memory_cap() == 16 * 2**30 // 5
    monkeypatch.setattr(module.os, "cpu_count", lambda: None)  # unknown: as if one CPU
    assert module.memory_cap() == 16 * 2**30 // 2


def test_the_mutation_run_caps_memory_before_mutmut_starts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """mutmut forks every mutant from its own process, so a cap set before it starts holds
    for each mutant (#1899)."""
    module = mutation_script()
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        'pytest_add_cli_args_test_selection = ["tests/"]\n', encoding="utf-8"
    )
    monkeypatch.setenv("MUTANTS", "sci2audio.textprep.citations*")
    monkeypatch.setenv("TESTS", "tests/unit/test_textprep_citations.py")
    monkeypatch.setenv("SLICE", "1")
    calls: list[object] = []
    monkeypatch.setattr(module, "memory_cap", lambda: 123)
    monkeypatch.setattr(module, "cap_memory", lambda limit: calls.append(("cap", limit)))

    def mutmut(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(("mutmut", command[1:]))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(module.subprocess, "run", mutmut)
    with pytest.raises(SystemExit) as stop:
        module.run()
    assert stop.value.code == 0
    assert calls == [
        ("cap", 123),
        ("mutmut", ["-m", "mutmut", "run", "sci2audio.textprep.citations*"]),
    ]


# A child Python that loads mutation.py and caps its own memory as the run does.
CAPPED = """
import importlib.util, resource, sys
spec = importlib.util.spec_from_file_location("m", ".github/scripts/mutation.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
limit = int(sys.argv[1]) if len(sys.argv) > 1 else module.memory_cap()
module.cap_memory(limit)
assert resource.getrlimit(resource.RLIMIT_DATA) == (limit, limit), "no cap"
"""


@pytest.mark.skipif(sys.platform != "linux", reason="the mutation runners are Linux")
def test_a_mutant_that_keeps_appending_ends_with_a_memory_error_under_the_cap() -> None:
    """The two looping mutants of `_Rules._mixed` append an edit on every pass; under the
    cap one ends with a MemoryError, a failed test, so it counts as killed and the runner
    lives (#1899). Without a cap this child stops after about 400 MB."""
    loop = "found = []\nfor n in range(3_000_000):\n    found.append((n, n + 1, '', 'x'))\n"
    child = subprocess.run(
        [sys.executable, "-c", CAPPED + loop, str(64 * 2**20)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert child.returncode == 1, child.stderr
    assert "MemoryError" in child.stderr


@pytest.mark.skipif(sys.platform != "linux", reason="the mutation runners are Linux")
def test_an_unmutated_test_run_passes_under_the_cap() -> None:
    """The cap leaves room for an ordinary run: mutmut's first, unmutated run of the tests
    must pass under it, or no mutant is checked (#1899)."""
    test = (
        "tests/unit/test_textprep_citations.py"
        "::test_in_a_bracket_with_other_text_only_the_citations_go"
    )
    run = f"import pytest\nsys.exit(pytest.main(['-q', '-p', 'no:cacheprovider', {test!r}]))\n"
    child = subprocess.run(
        [sys.executable, "-c", CAPPED + run],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert child.returncode == 0, child.stdout + child.stderr


def isolate_script():  # type: ignore[no-untyped-def]
    """`.github/scripts/isolate.py`, imported as a module."""
    script = ROOT / ".github" / "scripts" / "isolate.py"
    spec = importlib.util.spec_from_file_location("sci2audio_isolate", script)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SIX_BROWSER_TESTS = " ".join(
    f"tests/browser/test_listen_page_{n}.py::test_the_player_keeps_its_place_after_a_reload[{n}]"
    for n in range(6)
)


def test_a_long_isolation_request_gets_a_short_key_that_names_only_that_request() -> None:
    """The concurrency group joined every input, the test ids included, so six long ids made
    GitHub refuse the dispatch with no job and no message (#1076)."""
    key = isolate_script().request_key
    long = key(SIX_BROWSER_TESTS, "chromium firefox webkit", "false", "40", "stop")
    assert re.fullmatch(r"[0-9a-f]{16}", long)
    # the same request, written another way
    lines = SIX_BROWSER_TESTS.replace(" ", "\n")
    assert key(lines, "chromium,firefox webkit", "false", "40", "stop") == long
    for other in (
        (SIX_BROWSER_TESTS.split()[0], "chromium firefox webkit", "false", "40", "stop"),
        (SIX_BROWSER_TESTS, "chromium", "false", "40", "stop"),
        (SIX_BROWSER_TESTS, "chromium firefox webkit", "true", "40", "stop"),
        (SIX_BROWSER_TESTS, "chromium firefox webkit", "false", "80", "stop"),
        (SIX_BROWSER_TESTS, "chromium firefox webkit", "false", "40", "full"),
    ):
        assert key(*other) != long, other
    assert key("a b", "c", "false", "1", "stop") != key("a", "b c", "false", "1", "stop")


def test_the_isolation_plan_writes_the_request_key_beside_the_matrix(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("TESTS", SIX_BROWSER_TESTS)
    monkeypatch.setenv("BROWSERS", "chromium")
    monkeypatch.setenv("WEBKIT_MACOS", "false")
    monkeypatch.setenv("RUNS", "40")
    monkeypatch.setenv("RUNNERS", "2")
    monkeypatch.setenv("MODE", "full")
    module = isolate_script()
    module.matrix()
    lines = dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines())
    assert len(json.loads(lines["matrix"])["include"]) == 2
    assert lines["key"] == module.request_key(SIX_BROWSER_TESTS, "chromium", "false", "40", "full")


def test_a_repeated_isolation_request_cancels_the_older_and_another_runs_beside_it() -> None:
    """A newer run of the same request on the same branch cancels the older one, runner by
    runner; any other request runs beside it. The group holds only the short key, so no
    free-text input reaches it, whatever its length (#1076)."""
    isolate = (WORKFLOWS / "isolate.yml").read_text(encoding="utf-8")
    assert not re.search(r"^concurrency:", isolate, re.M)
    assert "key: ${{ steps.matrix.outputs.key }}" in block(isolate, "  plan:")
    assert "MODE: ${{ inputs.mode }}" in block(block(isolate, "  plan:"), "      - id: matrix")
    job = block(isolate, "  runs:")
    assert [line.strip() for line in block(job, "    concurrency:").splitlines()] == [
        "group: isolate-${{ github.ref }}-${{ needs.plan.outputs.key }}"
        "-${{ matrix.os }}-${{ matrix.browser }}-${{ matrix.slice }}",
        "cancel-in-progress: true",
    ]
    for workflow in WORKFLOWS.glob("*.yml"):
        text = workflow.read_text(encoding="utf-8")
        for group in re.findall(r"^\s+group: (.+)$", text, re.M):
            assert "inputs.tests" not in group, (workflow.name, group)


UNIT_TEST = "tests/unit/test_core.py::test_a_span_keeps_its_text"
BROWSER_TEST = "tests/browser/test_listen.py::test_the_player_starts"


def isolation_env(monkeypatch: pytest.MonkeyPatch, **values: str) -> None:
    """The plan's inputs as isolate.yml passes them, with `values` set over the defaults."""
    defaults = {
        "TESTS": UNIT_TEST,
        "BROWSERS": "chromium firefox webkit",
        "WEBKIT_MACOS": "false",
        "SYSTEMS": "ubuntu",
        "RUNS": "40",
        "RUNNERS": "2",
        "MODE": "stop",
        "SOURCE_REF": "",
        "SOURCE_FILE": "",
    }
    for name, value in {**defaults, **values}.items():
        monkeypatch.setenv(name, value)


def test_a_unit_test_is_isolated_on_each_system_asked_and_needs_no_browser(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#573: a unit test flaky on Windows had no path through the isolation workflow; the
    browsers asked apply to browser tests only, the systems asked to unit tests only."""
    isolation_env(monkeypatch, SYSTEMS="ubuntu windows,macos")
    cells, runs, runners = isolate_script().plan()
    assert (runs, runners) == (40, 2)
    assert cells == [
        {"os": system, "browser": "unit", "slice": k}
        for system in ("ubuntu-latest", "windows-latest", "macos-latest")
        for k in (1, 2)
    ]
    isolation_env(
        monkeypatch, TESTS=f"{UNIT_TEST} {BROWSER_TEST}", BROWSERS="chromium", RUNNERS="1"
    )
    cells, _, _ = isolate_script().plan()
    assert cells == [
        {"os": "ubuntu-latest", "browser": "chromium", "slice": 1},
        {"os": "ubuntu-latest", "browser": "unit", "slice": 1},
    ]
    isolation_env(
        monkeypatch, TESTS=BROWSER_TEST, SYSTEMS="windows", WEBKIT_MACOS="true", RUNNERS="1"
    )
    cells, _, _ = isolate_script().plan()
    assert [c["browser"] for c in cells] == ["chromium", "firefox", "webkit", "webkit"]
    assert {c["os"] for c in cells} == {"ubuntu-latest", "macos-latest"}


@pytest.mark.parametrize(
    "systems", ["", "linux", "ubuntu-latest", "ubuntu windows-latest", "ubuntu; windows"]
)
def test_the_isolation_plan_refuses_a_system_it_does_not_know(
    monkeypatch: pytest.MonkeyPatch, systems: str
) -> None:
    isolation_env(monkeypatch, SYSTEMS=systems)
    with pytest.raises(SystemExit):
        isolate_script().plan()


@pytest.mark.parametrize(
    "node",
    [
        "tests/unit/test_core.py",  # a whole file is out of scope (#573)
        "tests/test_x.py",
        "src/sci2audio/core.py::test_x",
        "tests/../src/x.py::test_y",
        "tests/unit/../../x.py::test_y",
        "tests\\unit\\test_core.py::test_x",
        "-ptests/unit/x.py::t",
        "--pdb",
        "/tests/unit/test_core.py::test_x",
        "unit/test_core.py::test_x",
    ],
)
def test_the_isolation_plan_refuses_anything_but_one_named_test_under_tests(
    monkeypatch: pytest.MonkeyPatch, node: str
) -> None:
    isolation_env(monkeypatch, TESTS=f"{UNIT_TEST} {node}")
    with pytest.raises(SystemExit):
        isolate_script().tests()


def test_the_isolation_plan_takes_unit_and_browser_node_ids_with_parameters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = [
        UNIT_TEST,
        "tests/unit/test_textprep_regression.py::test_the_script_is_the_expected_one[a-b]",
        "tests/unit/test_x.py::TestCase::test_y",
        BROWSER_TEST,
        "tests/browser/test_listen.py",  # a browser file stays allowed, as before #573
    ]
    isolation_env(monkeypatch, TESTS="\n".join(ids))
    module = isolate_script()
    assert module.tests() == ids
    assert module.unit_tests(ids) == ids[:3]
    assert module.browser_tests(ids) == ids[3:]


@pytest.mark.parametrize(
    ("ref", "file"),
    [
        ("main", ""),
        ("", "src/sci2audio/core.py"),
        ("-upload-pack=x", "src/sci2audio/core.py"),
        ("main:refs/heads/x", "src/sci2audio/core.py"),
        ("+main", "src/sci2audio/core.py"),
        ("a..b", "src/sci2audio/core.py"),
        ("main lol", "src/sci2audio/core.py"),
        ("554fb44", "src/sci2audio/core.py"),  # git fetch takes no short commit id
        # a pull request's head may come from a fork: the swap takes this repository's
        # own branches, tags and commits only (#573)
        ("refs/pull/1351/head", "src/sci2audio/core.py"),
        ("refs/pull/1351/merge", "src/sci2audio/core.py"),
        ("main", "tests/unit/test_core.py"),
        ("main", "src/../tests/unit/test_core.py"),
        ("main", "src/sci2audio/../../pyproject.toml"),
        ("main", "/src/sci2audio/core.py"),
        ("main", "src"),
        ("main", "src/"),
        ("main", "src\\sci2audio\\core.py"),
        ("main", "C:/src/sci2audio/core.py"),
        ("main", "src//sci2audio/core.py"),
        ("main", "-src/sci2audio/core.py"),
    ],
)
def test_the_isolation_plan_refuses_a_source_swap_outside_src_or_half_given(
    monkeypatch: pytest.MonkeyPatch, ref: str, file: str
) -> None:
    """AC-3 (#573): the swapped file is checked to lie under src/, and the ref is one name
    that git fetch cannot read as an option or as a refspec that writes a ref."""
    isolation_env(monkeypatch, SOURCE_REF=ref, SOURCE_FILE=file)
    with pytest.raises(SystemExit):
        isolate_script().source()


def test_the_isolation_plan_takes_a_source_swap_under_src(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = isolate_script()
    isolation_env(monkeypatch)
    assert module.source() is None
    full = "554fb44" + "0" * 33
    for ref in ("main", full, "v0.1.0", "release/0.1", "refs/tags/v0.1.0"):
        isolation_env(monkeypatch, SOURCE_REF=ref, SOURCE_FILE="src/sci2audio/textprep/numbers.py")
        assert module.source() == (ref, "src/sci2audio/textprep/numbers.py")
    # whitespace alone is no request, so the swap step does not run (#573)
    isolation_env(monkeypatch, SOURCE_REF="  ", SOURCE_FILE=" \n")
    assert module.source() is None


def test_a_short_commit_id_is_refused_with_a_word_on_hex_named_branches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    isolation_env(monkeypatch, SOURCE_REF="cafe", SOURCE_FILE="src/sci2audio/core.py")
    with pytest.raises(SystemExit) as stopped:
        isolate_script().source()
    message = str(stopped.value.code)
    assert "full 40-character" in message
    assert "refs/heads/cafe" in message


@pytest.mark.parametrize(
    ("ref", "file", "swap"),
    [
        ("", "", "false"),
        ("  ", "\n ", "false"),
        ("main", "src/sci2audio/core.py", "true"),
    ],
)
def test_the_isolation_plan_says_whether_a_swap_was_asked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, ref: str, file: str, swap: str
) -> None:
    """The swap step runs on the plan's word, not on the raw inputs, so inputs of only
    whitespace start no swap (#573)."""
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    isolation_env(monkeypatch, SOURCE_REF=ref, SOURCE_FILE=file)
    isolate_script().matrix()
    lines = dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines())
    assert lines["swap"] == swap


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],  # noqa: S607
        cwd=cwd, check=True, capture_output=True, text=True,
    )  # fmt: skip
    return done.stdout.strip()


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_the_source_swap_puts_that_refs_copy_of_the_file_in_place(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The "fails without the fix" proof (AC-3): the checkout is shallow, so the ref is
    fetched first; only the one file named changes, byte for byte."""
    origin = tmp_path / "origin"
    (origin / "src" / "pkg").mkdir(parents=True)
    git(origin, "init", "-q", "-b", "main")
    (origin / "src" / "pkg" / "rule.py").write_bytes(b"OLD = 1\r\n")
    (origin / "src" / "pkg" / "other.py").write_text("A = 1\n", encoding="utf-8")
    git(origin, "add", ".")
    git(origin, "commit", "-q", "-m", "old")
    old = git(origin, "rev-parse", "HEAD")
    (origin / "src" / "pkg" / "rule.py").write_text("NEW = 2\n", encoding="utf-8")
    (origin / "src" / "pkg" / "other.py").write_text("A = 2\n", encoding="utf-8")
    git(origin, "commit", "-q", "-am", "new")
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", "--depth=1", origin.as_uri(), str(clone))
    isolation_env(monkeypatch, SOURCE_REF=old, SOURCE_FILE="src/pkg/rule.py")
    isolate_script().swap(clone)
    # The swap writes the blob as stored at that ref. Windows' git (core.autocrlf) stores
    # the CRLF fixture with LF, so the expected bytes are read from the ref itself, never
    # assumed from the platform.
    stored = subprocess.run(
        ["git", "cat-file", "blob", f"{old}:src/pkg/rule.py"],  # noqa: S607
        cwd=origin, check=True, capture_output=True,
    ).stdout  # fmt: skip
    assert stored.rstrip(b"\r\n") == b"OLD = 1"
    assert (clone / "src" / "pkg" / "rule.py").read_bytes() == stored
    assert (clone / "src" / "pkg" / "other.py").read_text(encoding="utf-8") == "A = 2\n"
    # a full clone, as on a developer's machine, stays full
    full = tmp_path / "full"
    git(tmp_path, "clone", "-q", origin.as_uri(), str(full))
    isolation_env(monkeypatch, SOURCE_REF="main", SOURCE_FILE="src/pkg/rule.py")
    isolate_script().swap(full)
    assert git(full, "rev-parse", "--is-shallow-repository") == "false"


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
@pytest.mark.parametrize("named", ["src/pkg/link.py", "src/pkg/folder"])
def test_the_source_swap_writes_only_a_regular_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, named: str
) -> None:
    """A symlink at the ref would make the swap write its target path as the file, and a
    folder has no content to write; both are refused before anything is written (#573).
    """
    origin = tmp_path / "origin"
    (origin / "src" / "pkg" / "folder").mkdir(parents=True)
    git(origin, "init", "-q", "-b", "main")
    (origin / "src" / "pkg" / "folder" / "inner.py").write_text("B = 1\n", encoding="utf-8")
    # a symlink stored by hand, so the test needs no symlink rights on Windows
    blob = subprocess.run(
        ["git", "hash-object", "-w", "--stdin"],  # noqa: S607
        cwd=origin, input=b"../../pyproject.toml", check=True, capture_output=True,
    ).stdout.decode().strip()  # fmt: skip
    git(origin, "update-index", "--add", "--cacheinfo", f"120000,{blob},src/pkg/link.py")
    git(origin, "add", "src")
    git(origin, "commit", "-q", "-m", "shapes")
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", "--no-checkout", origin.as_uri(), str(clone))
    isolation_env(monkeypatch, SOURCE_REF="main", SOURCE_FILE=named)
    with pytest.raises(SystemExit, match="not a regular file"):
        isolate_script().swap(clone)
    assert not (clone / named).exists()


def test_a_unit_runner_runs_only_the_unit_tests_without_browser_options(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    module = isolate_script()
    isolation_env(monkeypatch, TESTS=f"{UNIT_TEST} {BROWSER_TEST}", RUNS="3", RUNNERS="1")
    for name, value in {"BROWSER": "unit", "SLICE": "1", "RUNNER_LABEL": "windows-latest"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("OUT", str(tmp_path))
    commands: list[list[str]] = []

    def fake_run(command: list[str], check: bool) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        junit = next(a for a in command if a.startswith("--junitxml="))[len("--junitxml=") :]
        Path(junit).write_text(
            '<testsuites><testsuite><testcase classname="tests.unit.test_core" '
            'name="test_a_span_keeps_its_text"/></testsuite></testsuites>',
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(module.subprocess, "run", fake_run)
    module.run()
    assert len(commands) == 3
    for command in commands:
        assert command[-1] == UNIT_TEST
        assert BROWSER_TEST not in command
        assert "--run-quarantined" in command
        assert command[1:3] == ["-m", "pytest"]
        assert not {"-m", "browser", "--browser", "--tracing", "--screenshot"} & set(command[3:])
    record = json.loads((tmp_path / "counts.json").read_text(encoding="utf-8"))
    assert record["browser"] == "unit"
    assert record["os"] == "windows-latest"
    assert (record["runs"], record["red_runs"], record["finished"]) == (3, [], True)


def test_the_isolation_summary_counts_unit_tests_per_system(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """AC-2 (#573): done/asked per system and test, as for browsers; a system that did not
    report leaves the summary red."""
    module = isolate_script()
    isolation_env(monkeypatch, SYSTEMS="ubuntu windows", RUNS="3", RUNNERS="1", MODE="full")
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    name = "tests.unit.test_core::test_a_span_keeps_its_text"
    report = {
        "browser": "unit", "os": "windows-latest", "slice": 1, "runs": 3, "red_runs": [],
        "finished": True, "counts": {f"{name}\tpassed": 3},
    }  # fmt: skip
    (tmp_path / "all" / "w").mkdir(parents=True)
    (tmp_path / "all" / "w" / "counts.json").write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(SystemExit):
        module.summary(tmp_path / "all")
    text = summary.read_text(encoding="utf-8")
    assert "| unit (windows-latest) | 3 / 3 | 0: none |" in text
    assert "| unit (ubuntu-latest) | 0 / 3 | 0: none |" in text
    assert f"| unit (windows-latest) | `{name}` | 3 | 0 | 0 | 0 |" in text
    assert "- unit, ubuntu-latest, runner 1: did not report" in text
    (tmp_path / "all" / "u").mkdir()
    report["os"] = "ubuntu-latest"
    (tmp_path / "all" / "u" / "counts.json").write_text(json.dumps(report), encoding="utf-8")
    summary.unlink()
    module.summary(tmp_path / "all")
    assert "**Green:**" in summary.read_text(encoding="utf-8")


def test_the_isolation_summary_names_a_swapped_source_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    module = isolate_script()
    isolation_env(
        monkeypatch, RUNS="1", RUNNERS="1",
        SOURCE_REF="release/0.1", SOURCE_FILE="src/sci2audio/textprep/numbers.py",
    )  # fmt: skip
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    (tmp_path / "all").mkdir()
    with pytest.raises(SystemExit):
        module.summary(tmp_path / "all")
    text = summary.read_text(encoding="utf-8")
    assert "`src/sci2audio/textprep/numbers.py` as at `release/0.1`" in text


def test_a_source_swap_or_system_choice_is_another_isolation_request() -> None:
    key = isolate_script().request_key
    base = (UNIT_TEST, "chromium", "false", "40", "stop")
    assert key(*base, "ubuntu", "") != key(*base, "windows", "")
    assert key(*base, "ubuntu windows", "") == key(*base, "ubuntu,windows", "")
    assert key(*base, "ubuntu", "") != key(*base, "ubuntu", "main src/sci2audio/core.py")


def test_unit_tests_reach_the_isolation_workflow_only_through_the_environment() -> None:
    """AC-1, AC-4 (#573): systems and the source swap are inputs; no expression is written
    into a script; the browser steps are left out on a unit runner; the summary sees every
    input the plan saw, so it rebuilds the same runners."""
    isolate = (WORKFLOWS / "isolate.yml").read_text(encoding="utf-8")
    inputs = block(isolate, "    inputs:").splitlines()
    for name in ("tests", "systems", "source_ref", "source_file"):
        assert f"      {name}:" in inputs, name
    for script in re.findall(r"^\s+run: (.+(?:\n\s{10,}.+)*)", isolate, re.M):
        assert "${{" not in script, script
    job = block(isolate, "  runs:")
    for step in ("Install the browser for Playwright", "Where the Playwright browsers go"):
        found = re.search(rf"- name: {step}.*\n(?:\s+id: \w+\n)?\s+if: (.+)", job)
        assert found, step
        assert "matrix.browser != 'unit'" in found[1], step
    assert re.search(r"- uses: actions/cache@\S+ .*\n\s+if: matrix.browser != 'unit'", job)
    swap = re.search(r"- name: (.*source file.*)\n((?:\s{8}.+\n)+)", job)
    assert swap, "the source swap step"
    assert "if: needs.plan.outputs.swap == 'true'" in swap[2]
    assert "swap: ${{ steps.matrix.outputs.swap }}" in block(isolate, "  plan:")
    # a run that swaps a source file must not publish its cache for other workflows
    setup_uv = re.search(r"- uses: astral-sh/setup-uv@\S+ .*\n((?: {8,}.+\n)+)", job)
    assert setup_uv, "setup-uv in the runs job"
    assert "save-cache: false" in setup_uv[1]
    assert "SOURCE_REF: ${{ inputs.source_ref }}" in swap[2]
    assert "SOURCE_FILE: ${{ inputs.source_file }}" in swap[2]
    assert "isolate.py swap" in swap[2]
    assert job.index("isolate.py swap") < job.index("isolate.py run")
    plan_step = block(block(isolate, "  plan:"), "      - id: matrix")
    summary_job = block(isolate, "  summary:")
    for name in ("TESTS", "BROWSERS", "WEBKIT_MACOS", "SYSTEMS", "RUNS", "MODE"):
        assert f"{name}: ${{{{ inputs." in plan_step, name
        assert f"{name}: ${{{{ inputs." in summary_job, name
    for name in ("SOURCE_REF", "SOURCE_FILE"):
        assert f"{name}: ${{{{ inputs." in plan_step, name
        assert f"{name}: ${{{{ inputs." in summary_job, name


def test_mutation_leaves_out_the_copied_html_parser_and_nothing_else() -> None:
    """#633: htmlparser.py is CPython's HTML parser copied verbatim (#175, D-777), never
    edited here, so its mutants only cost a run's time. mutmut matches `do_not_mutate`
    with fnmatch against each file as it walks `source_paths`; every other file of the
    package keeps its mutants."""
    mutmut = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["mutmut"]
    walked = sorted(
        path.relative_to(ROOT).as_posix()
        for source in mutmut["source_paths"]
        for path in (ROOT / source).rglob("*.py")
    )
    left_out = [p for p in walked if any(fnmatch.fnmatch(p, g) for g in mutmut["do_not_mutate"])]
    assert left_out == ["src/sci2audio/extraction/htmlparser.py"]
    assert len(walked) > 100


def test_mutmut_copies_every_root_file_the_unit_tests_open() -> None:
    """mutmut copies only src/, tests/ and `also_copy` into its tree, so a unit test that
    opens another root file fails its unmutated run there and no mutant is checked (#1093;
    `.pre-commit-config.yaml` since #1177, #633)."""
    mutmut = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["mutmut"]
    copied = {path.rstrip("/") for path in mutmut["also_copy"]} | {"src", "tests"}
    # the whole path, so a folder copied in part (.claude/rules, not .claude) is checked too
    opened = {
        "/".join(re.findall(r'"([\w.-]+)"', chain))
        for path in (ROOT / "tests" / "unit").glob("*.py")
        for chain in re.findall(r'ROOT((?: / "[\w.-]+")+)', path.read_text(encoding="utf-8"))
    }
    assert {".github/workflows", "pyproject.toml", ".claude/rules/tests.md"} <= opened
    missing = [
        name
        for name in opened
        if not any(name == root or name.startswith(root + "/") for root in copied)
    ]
    assert sorted(missing) == []


def test_a_folder_that_is_no_checkout_of_its_own_is_told_apart(tmp_path: Path) -> None:
    """mutmut runs the tests in its copy of the tree, where git lists the repository's files
    and not the copy's (#1093); the tests that read the tracked files skip there. A made-up
    repository, so this holds in that copy too."""
    git = shutil.which("git")
    assert git is not None
    checkout, copy, outside = tmp_path / "checkout", tmp_path / "checkout" / "mutants", tmp_path
    copy.mkdir(parents=True)
    subprocess.run([git, "init", "-q", str(checkout)], check=True)
    assert own_checkout(checkout)
    assert not own_checkout(copy)  # mutmut's copy lies inside the checkout
    assert not own_checkout(outside)


def test_a_shard_warns_of_unused_snapshots_and_a_whole_run_fails_on_them() -> None:
    """syrupy counts a snapshot as selected when any case of its test ran, so a shard that
    runs some cases of a parametrized golden-file test reads the others' snapshots as unused
    and failed with every test passed (#1153's run 46067260939). The whole-suite legs keep
    failing on a snapshot really left unused: macOS, Windows and 3.13 under `ci:full`, which a
    golden-file PR needs anyway (D-69), and on every push to main."""
    fast = block(
        block(CI, "  tests:"), "      - name: Fast tests (unit, property-based, golden files)"
    )
    assert 'then set -- "@$RUNNER_TEMP/shard.txt" --snapshot-warn-unused; fi' in fast
    assert fast.count("--snapshot-warn-unused") == 1  # only inside the shard's branch


CODEQL_STEP = re.compile(r"^\s+(?:- )?uses: (github/codeql-action/[\w-]+)@(\S+)", re.M)

NEW_PIN, OLD_PIN = (
    "915412ff23e8b7659517e607487dbeae018f2934",
    "0d0fd3d3a7b1a2c6e4f7f3c1d2b6a9e8f7c6b5a4",
)
MIXED_CODEQL = f"""\
jobs:
  analyze:
    steps:
      - uses: github/codeql-action/init@{NEW_PIN} # v4.39.5
      - uses: github/codeql-action/analyze@{OLD_PIN} # v4.39.4
"""


def codeql_pins(workflow: str) -> set[str]:
    """The pins a workflow's `github/codeql-action/*` steps run: the action refuses a
    workflow whose steps run different versions (#1482)."""
    return {pin for _, pin in CODEQL_STEP.findall(workflow)}


def test_a_workflow_whose_codeql_steps_run_different_pins_is_told_apart() -> None:
    assert codeql_pins(MIXED_CODEQL) == {NEW_PIN, OLD_PIN}
    assert codeql_pins(MIXED_CODEQL.replace(OLD_PIN, NEW_PIN)) == {NEW_PIN}


def test_every_codeql_step_of_a_workflow_runs_the_same_pin() -> None:
    """#1482: Dependabot bumped `init` and `analyze` in two PRs (#1466, #1467); each alone
    failed every Analyze job while its gate stayed green."""
    seen = 0
    for path in sorted(WORKFLOWS.glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        seen += len(CODEQL_STEP.findall(text))
        assert len(codeql_pins(text)) <= 1, (path.name, codeql_pins(text))
    assert seen >= 2  # init and analyze at least


def test_dependabot_bumps_every_codeql_step_in_one_pr() -> None:
    """#1482: one group holds every `github/codeql-action/*` step, so a bump arrives as one
    PR; the uv groups stay as they were."""
    dependabot = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    actions = block(dependabot, "  - package-ecosystem: github-actions")
    group = block(block(actions, "    groups:"), "      codeql-action:")
    patterns = re.fullmatch(r'\s+patterns: \["([^"]+)"\]', group)
    assert patterns, group
    steps = {
        name
        for path in WORKFLOWS.glob("*.yml")
        for name, _ in CODEQL_STEP.findall(path.read_text(encoding="utf-8"))
    }
    assert steps >= {"github/codeql-action/init", "github/codeql-action/analyze"}
    assert all(fnmatch.fnmatchcase(step, patterns[1]) for step in steps), steps
    assert not fnmatch.fnmatchcase("actions/checkout", patterns[1])
    uv = block(dependabot, "  - package-ecosystem: uv")
    assert code_of(block(uv, "    groups:")) == (
        'dev-tools:\ndependency-type: development\nexclude-patterns: ["anthropic"]'
    )


def test_dependabot_holds_back_the_updates_that_would_block_the_dev_tools() -> None:
    """#2990: `anthropic` runs the AI chooser, so its update is a pull request of its own;
    pip-licenses 6 reads whole licence texts, and the GPL's own names the Affero GPL.
    #3004: no English voice loads with torch 2.16."""
    dependabot = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    uv = block(dependabot, "  - package-ecosystem: uv")
    assert code_of(block(uv, "    ignore:")) == (
        '- dependency-name: pip-licenses\nupdate-types: ["version-update:semver-major"]\n'
        '- dependency-name: torch\nversions: [">=2.16"]'
    )


def quarantine_script(workflow: str) -> str:
    """The script of the lint job's quarantine step, as bash receives it."""
    text = (WORKFLOWS / workflow).read_text(encoding="utf-8")
    step = block(
        block(text, "  lint:"), "      - name: Quarantined tests (listed in the job summary)"
    )
    lines = step.splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "run: |")
    return textwrap.dedent("\n".join(lines[start + 1 :])) + "\n"


def run_quarantine_step(tmp_path: Path, workflow: str, output: str, code: int) -> tuple[int, str]:
    """The step under `bash -e` (the runner's default shell: no pipefail), with a `uv` that
    prints `output` and exits with `code` in place of the collection."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (tmp_path / "output.txt").write_text(output, encoding="utf-8")
    fake = bin_dir / "uv"
    fake.write_text(f'#!/bin/sh\ncat "{tmp_path / "output.txt"}"\nexit {code}\n', encoding="utf-8")
    fake.chmod(0o755)
    summary = tmp_path / "summary.md"
    bash = shutil.which("bash")
    assert bash is not None
    done = subprocess.run(
        [bash, "-e", "-c", quarantine_script(workflow)],
        cwd=tmp_path,
        env={
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "GITHUB_STEP_SUMMARY": str(summary),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, summary.read_text(encoding="utf-8")


LISTED = "  #42 a reason: tests/unit/test_x.py::test_y"


@pytest.mark.skipif(sys.platform == "win32", reason="the step runs on Linux; needs a POSIX sh")
@pytest.mark.parametrize("workflow", ["ci.yml", "gate.yml"])
@pytest.mark.parametrize(
    ("output", "code", "listed"),
    [
        (f"1 quarantined test(s):\n{LISTED}\n\n1 test collected\n", 0, LISTED),
        ("no tests collected\n", 5, "none"),
        ("error: unrecognized arguments: --browser\n", 4, "collection failed (exit 4)"),
        ("ERROR tests/unit/test_x.py\n1 error\n", 2, "collection failed (exit 2)"),
    ],
    ids=["listed", "nothing-collected", "usage-error", "collection-error"],
)
def test_the_quarantine_summary_says_when_the_collection_failed(
    tmp_path: Path, workflow: str, output: str, code: int, listed: str
) -> None:
    """#1289: without pipefail pytest's exit status was lost, so a collection that failed
    read "none", which the release checklist takes for "nothing quarantined". Exit 5 is
    pytest's "nothing collected", the real "none"; the step never fails the lint job."""
    returncode, summary = run_quarantine_step(tmp_path, workflow, output, code)
    assert returncode == 0
    assert summary.split("```\n")[1] == listed + "\n", summary
