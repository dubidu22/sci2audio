"""The promises of the gate and of the full run on `integration` that a reader of the YAML can
miss (docs/adr/0001): untrusted code meets no secret and no write token, the full run is never
cancelled, the gate's checks are CI's own, and every name the tools read is the name the
workflows give."""

from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
CI = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
GATE = (WORKFLOWS / "gate.yml").read_text(encoding="utf-8")
FULL = (WORKFLOWS / "integration.yml").read_text(encoding="utf-8")


def load(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


BREAKER = load(".github/scripts/breaker.py", "sci2audio_breaker_for_workflows")
MERGE = load("scripts/merge_pr.py", "sci2audio_merge_pr_for_workflows")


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


def code(text: str) -> str:
    """The YAML without its comments, which may name what the workflow must not do."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


# ---- the gate ------------------------------------------------------------------------------


def test_the_gate_runs_on_prs_into_integration_only_and_on_no_label() -> None:
    trigger = block(GATE, "on:")
    assert trigger.split() == [
        "pull_request:",
        "branches:",
        "[integration]",
        "types:",
        "[opened,",
        "synchronize,",
        "reopened,",
        "edited]",
    ]


def test_a_pr_whose_base_is_changed_to_integration_gets_a_gate_run() -> None:
    """Changing the base fires "edited" and nothing else; without it the PR has no gate."""
    assert "edited" in block(GATE, "on:")


def test_code_from_a_fork_meets_no_secret_and_no_write_token() -> None:
    """Both workflows: no `pull_request_target`; the gate, which a fork's PR starts, names no
    secret and asks for no write permission."""
    assert "pull_request_target" not in code(GATE)
    assert "pull_request_target" not in code(FULL)
    assert "secrets." not in code(GATE)
    assert ": write" not in code(GATE)
    assert block(GATE, "permissions:").split() == ["contents:", "read"]
    assert "pull_request" not in block(FULL, "on:")


def test_no_checkout_keeps_its_token() -> None:
    for text in (GATE, FULL):
        checkouts = text.count("uses: actions/checkout@")
        assert checkouts
        assert text.count("persist-credentials: false") == checkouts


def test_a_newer_push_cancels_the_older_gate_run_of_its_pr() -> None:
    concurrency = block(GATE, "concurrency:")
    assert "group: gate-${{ github.event.pull_request.number }}" in concurrency
    assert "cancel-in-progress: true" in concurrency


def job_body(text: str, name: str) -> str:
    """A job without the comment lines that introduce the job after it."""
    lines = block(text, f"  {name}:").rstrip().splitlines()
    while lines and (not lines[-1].strip() or lines[-1].startswith("  #")):
        lines.pop()
    return "\n".join(lines)


def test_the_gates_quick_checks_are_cis_own_word_for_word() -> None:
    """So the gate and the full run never disagree about lint, licences, security or types."""
    for name in ("lint", "licences", "security", "types"):
        assert job_body(GATE, name) == job_body(CI, name), name


def test_the_gate_runs_no_test() -> None:
    assert 'pytest -m "not slow' not in GATE
    assert "playwright" not in GATE
    assert "matrix" not in code(GATE)


def test_the_gate_asks_the_breaker_with_the_prs_branch_and_labels() -> None:
    breaker = block(GATE, "  breaker:")
    assert "python3 .github/scripts/breaker.py" in breaker
    assert "PR_HEAD: ${{ github.head_ref }}" in breaker
    assert "PR_LABELS: ${{ toJSON(github.event.pull_request.labels.*.name) }}" in breaker
    fork = "github.event.pull_request.head.repo.full_name != github.repository"
    assert f"PR_FORK: ${{{{ {fork} }}}}" in breaker
    assert "actions: read" in breaker
    # the base branch's script decides, never the copy a PR brings along
    assert "ref: ${{ github.event.pull_request.base.sha }}" in breaker
    # the branch name and the labels reach the script through the environment, not the shell
    assert "${{" not in breaker.split("run:")[1]


def test_gate_passed_needs_every_job_and_runs_whatever_they_did() -> None:
    passed = block(GATE, "  gate-passed:")
    assert "    needs: [lint, licences, security, types, breaker]" in passed
    assert re.search(r"^    if: always\(\)$", passed, re.M)
    for result in ("failure", "cancelled", "skipped"):
        assert f"contains(needs.*.result, '{result}')" in passed


def test_the_merge_script_reads_the_gate_by_the_names_the_workflow_gives() -> None:
    assert GATE.splitlines()[0] == f"name: {MERGE.GATE_WORKFLOW}"
    assert f"    name: {MERGE.GATE}" in block(GATE, "  gate-passed:")


# ---- the full run ----------------------------------------------------------------------------


def test_the_full_run_starts_on_a_push_to_integration_or_by_hand() -> None:
    assert block(FULL, "on:").split() == [
        "push:",
        "branches:",
        "[integration]",
        "workflow_dispatch:",
    ]
    assert (WORKFLOWS / BREAKER.WORKFLOW).name == "integration.yml"


def test_one_full_run_at_a_time_and_none_is_ever_cancelled() -> None:
    concurrency = block(FULL, "concurrency:")
    assert "cancel-in-progress: false" in concurrency
    # one group for integration; a run by hand on another branch has its own, or it would
    # take the place of the push that waits
    assert "group: integration-ci-${{ github.ref }}" in concurrency


def test_a_run_by_hand_on_another_branch_reports_and_promotes_nothing() -> None:
    for name in ("full-run", "report", "promote"):
        condition = re.search(r"^    if: (.+)$", block(FULL, f"  {name}:"), re.M)
        assert condition, name
        assert "github.ref == 'refs/heads/integration'" in condition[1], name


def test_the_full_run_is_ci_itself_with_one_rerun() -> None:
    full = block(FULL, "  full-run:")
    assert "    uses: ./.github/workflows/ci.yml" in full
    assert "      rerun: true" in full
    call = block(CI, "  workflow_call:")
    assert "rerun:" in call
    assert "default: false" in call


def test_ci_tries_a_test_again_only_when_it_is_called_with_rerun() -> None:
    """The plugin is unloaded by default; a PR run, a push to main or a release branch and a
    run by hand pass no `--reruns`, so a flake stays a failure there."""
    lines = CI.splitlines()
    asked = [n for n, line in enumerate(lines) if "--reruns" in line]
    assert len(asked) == 2  # the fast tests and the browser tests
    for n in asked:
        assert lines[n - 1].strip() == 'if [ "$RERUN" = true ]; then', lines[n - 1]
        assert "-p rerunfailures --reruns 1 --junitxml=" in lines[n]
        assert '-o junit_suite_name="$LEG"' in lines[n]
    assert CI.count("RERUN: ${{ inputs.rerun }}") == 2


def test_each_leg_names_its_junit_file_after_its_own_job() -> None:
    """The report matches a JUnit file to the job that wrote it by this name."""
    for job in ("tests", "browser"):
        body = block(CI, f"  {job}:")
        name = re.search(r"^    name: (.+)$", body, re.M)
        leg = re.search(r"^          LEG: (.+)$", body, re.M)
        assert name, job
        assert leg, job
        assert leg[1] == name[1], job
        assert BREAKER.is_test_job(name[1]), job


def test_no_leg_of_the_full_run_stops_another() -> None:
    """With fail-fast, GitHub would cancel the legs still waiting when one fails, and they
    would read as jobs that got no runner."""
    for job in ("tests", "browser"):
        assert "      fail-fast: false" in block(CI, f"  {job}:"), job


def test_each_leg_uploads_its_junit_file_also_when_it_failed() -> None:
    for job in ("tests", "browser"):
        body = block(CI, f"  {job}:")
        upload = body[body.index("The JUnit file of this leg") :]
        assert "if: always() && inputs.rerun" in upload, job
        assert "name: junit-" in upload, job
        assert "if-no-files-found: ignore" in upload, job
    assert "pattern: junit-*" in block(FULL, "  report:")


def test_the_legs_a_promotion_must_see_are_the_jobs_ci_runs() -> None:
    """A leg renamed or dropped in ci.yml would otherwise stop every promotion without macOS,
    or, the other way round, go unnoticed."""
    names = set()
    for job_id in ("lint", "licences", "security", "types"):
        names.add(re.search(r"^    name: (.+)$", block(CI, f"  {job_id}:"), re.M)[1])  # type: ignore[index]
    names |= {f"tests (ubuntu-latest, {n}/3)" for n in (1, 2, 3)}
    names |= {"tests (windows-latest)", "tests (ubuntu-latest, py3.13)"}
    names |= {f"browser (Linux, Chromium, {n}/3)" for n in (1, 2, 3)}
    assert set(BREAKER.MUST_RUN) == names
    matrix = block(CI, "  tests:")
    for leg in ('{"os":"ubuntu-latest","shard":3}', '{"os":"windows-latest"}', '"python":"3.13"'):
        assert leg in matrix
    assert BREAKER.SPARE == ("tests (macos-latest)",)
    assert '{"os":"macos-latest"}' in matrix


def test_the_tools_know_the_jobs_that_only_follow_the_others() -> None:
    names = {
        re.search(r"^    name: (.+)$", block(FULL, f"  {job}:"), re.M)[1]  # type: ignore[index]
        for job in ("full-run", "report", "promote")
    }
    assert names == {"full run", "report", "promote"}
    assert names < set(BREAKER.AFTER)
    assert "CI passed" in BREAKER.AFTER
    assert "    name: CI passed" in block(CI, "  ci-passed:")


CI_PASSED = load(".github/scripts/ci_passed.py", "sci2audio_ci_passed_for_workflows")


def test_ci_passed_leaves_out_the_same_jobs_of_the_caller_as_the_breaker() -> None:
    assert set(CI_PASSED.AFTER) == {"full run", "report", "promote"}
    assert set(CI_PASSED.AFTER) | {CI_PASSED.SELF} == set(BREAKER.AFTER)


def test_the_full_run_grants_every_permission_a_ci_job_asks_for() -> None:
    """A called workflow may ask for less than its caller grants, never more: one permission
    too many in ci.yml would stop every full run before its first job, and no PR run of CI
    would show it."""
    asked = set()
    lines = CI.splitlines()
    for n, line in enumerate(lines):
        if line.strip() == "permissions:":
            indent = len(line) - len(line.lstrip())
            for entry in lines[n + 1 :]:
                if not entry.strip() or len(entry) - len(entry.lstrip()) <= indent:
                    break
                asked.add(entry.split("#")[0].strip())
    granted = block(block(FULL, "  full-run:"), "    permissions:")
    assert asked <= {line.split("#")[0].strip() for line in granted.splitlines()}
    assert "contents: read" in asked


def test_the_full_run_has_no_job_that_is_reported_only() -> None:
    """Firefox and WebKit run in CI for a PR that changes a web path; a full run is no PR, so
    the job is skipped there and every job that ran counts."""
    assert "    if: needs.web-paths.outputs.web == 'true'" in block(CI, "  browser-reported:")
    paths = block(CI, "  web-paths:")
    not_a_pr = paths[paths.index('if [ -z "$PR" ]; then') :]
    assert not_a_pr.splitlines()[1].strip() == 'echo "web=false" >> "$GITHUB_OUTPUT"'
    assert "pull_request" not in block(FULL, "on:")


def test_the_report_runs_for_a_red_run_but_not_for_a_cancelled_one() -> None:
    report = block(FULL, "  report:")
    assert "    needs: full-run" in report
    assert "!cancelled()" in report
    assert 'integration_report.py "$RUNNER_TEMP/junit"' in report
    assert "fetch-depth: 0" in report  # the suspect window is read from the history


def test_the_report_and_the_promotion_have_only_the_permissions_they_use() -> None:
    assert block(FULL, "permissions:").split() == ["contents:", "read"]
    wanted = {
        "full-run": {"contents: read", "actions: read", "pull-requests: read"},
        "report": {"contents: read", "actions: read", "issues: write", "pull-requests: write"},
        "promote": {"contents: read", "actions: read", "issues: write"},
    }
    for job, permissions in wanted.items():
        found = block(FULL, f"  {job}:")
        granted = {
            line.split("#")[0].strip() for line in block(found, "    permissions:").splitlines()
        }
        assert granted == permissions, job


def test_the_promote_job_asks_whether_this_run_may_move_main_and_every_step_follows() -> None:
    """A run that lacked nothing but the macOS runner ends as a failure and still promotes,
    so the job cannot go by the run's result: its first step reads the run's jobs, and no
    other step runs without its yes."""
    promote = block(FULL, "  promote:")
    assert "    needs: full-run" in promote
    assert "!cancelled()" in promote.split("steps:")[0]
    assert "needs.full-run.result" not in promote
    steps = promote.split("      - name: ")[1:]
    assert steps[0].startswith("May this run move main")
    assert "id: allowed" in steps[0]
    assert "python3 -I .github/scripts/breaker.py --may-promote" in steps[0]
    assert "RUN_ID: ${{ github.run_id }}" in steps[0]
    assert "RUN_ATTEMPT: ${{ github.run_attempt }}" in steps[0]
    assert "continue-on-error" not in steps[0]
    for step in steps[1:]:
        (condition,) = re.findall(r"^        if: (.+)$", step, re.M)
        gated = condition.startswith("steps.allowed.outputs.promote == 'true' && ")
        gated = gated or condition == "steps.allowed.outputs.promote == 'true'"
        assert gated or condition == "failure()", step.splitlines()[0]
        assert "||" not in condition
        assert "always()" not in condition
    assert 'git merge-base --is-ancestor origin/main "$SHA"' in promote
    assert "SHA: ${{ github.sha }}" in promote


BASH = shutil.which("bash") or ""


@pytest.mark.skipif(not BASH, reason="needs bash to parse the scripts")
@pytest.mark.parametrize("workflow", ["integration.yml", "gate.yml", "ci.yml"])
def test_every_script_of_the_flows_workflows_is_one_bash_can_read(workflow: str) -> None:
    """Found at the first live promotion (#1440): an apostrophe inside `${said:-...}` made
    bash look for a second one to the end of the script, so the step that moves main died
    before it pushed. Nothing had ever run that script; this at least reads each one."""
    text = (WORKFLOWS / workflow).read_text(encoding="utf-8")
    scripts = re.findall(r"^( +)run: \|\n((?:\1  .*\n|\n)+)", text, re.M)
    assert scripts
    for indent, body in scripts:
        script = "\n".join(line[len(indent) + 2 :] for line in body.splitlines())
        script = re.sub(r"\$\{\{.*?\}\}", "X", script)  # what GitHub fills in before bash sees it
        read = subprocess.run(  # bash only reads the script here, it runs nothing
            # as bytes: in text mode Windows would send each line end as CR LF, which bash refuses
            [BASH, "-n"],
            input=script.encode(),
            capture_output=True,
            check=False,
        )
        assert read.returncode == 0, read.stderr.decode() + script


def test_the_promotion_is_live() -> None:
    assert "  PROMOTE: live" in block(FULL, "env:").splitlines()


def test_only_the_promote_job_holds_the_apps_key_and_pushes() -> None:
    """The key can move main: it is read in one job, behind the environment only the branch
    integration may use, and nowhere else in the workflows."""
    promote = block(FULL, "  promote:")
    assert "    environment: integration" in promote
    rest = code(FULL).replace(code(promote), "")
    for text in (rest, code(GATE), code(CI)):
        assert "PROMOTE_APP" not in text
        assert "git push" not in text
    assert code(promote).count("git push") == 1


def test_the_token_is_the_apps_for_this_job_and_writes_contents_and_workflows_only() -> None:
    promote = block(FULL, "  promote:")
    token = promote[promote.index("A token of the promotion App") :].split("- name:")[0]
    assert "env.PROMOTE == 'live'" in token
    assert re.search(r"uses: actions/create-github-app-token@[0-9a-f]{40} # v", token)
    assert "client-id: ${{ secrets.PROMOTE_APP_CLIENT_ID }}" in token
    assert "private-key: ${{ secrets.PROMOTE_APP_KEY }}" in token
    granted = sorted(re.findall(r"permission-([a-z-]+): (\w+)", token))
    assert granted == [("contents", "write"), ("workflows", "write")]


def test_main_is_moved_forward_only_to_the_tested_commit() -> None:
    promote = block(FULL, "  promote:")
    push = promote[promote.index("Move main to this commit") :].split("- name:")[0]
    assert "env.PROMOTE == 'live'" in push
    assert '"${SHA}:refs/heads/main"' in push
    assert "SHA: ${{ github.sha }}" in push
    assert "--force" not in push
    assert "+${SHA}" not in push
    # the token reaches the shell through the environment, and a refusal goes to the owner
    assert "${{" not in push.split("run: |")[1]
    assert "WHY=" in push
    assert "nothing to move" in push  # a run on main's own commit does not claim a move
    # the check that main can be fast-forwarded comes before the push
    assert promote.index("git merge-base --is-ancestor") < promote.index("Move main to this commit")


def test_ci_starts_no_run_for_a_push_to_main_and_none_for_a_pr_into_integration() -> None:
    """main holds only commits the full run passed, so a push there needs no second run; a PR
    into integration gets the gate, and all of CI only through the label ci:full."""
    trigger = block(CI, "on:")
    assert block(trigger, "  push:").strip() == 'branches: ["release/**"]'
    pulls = block(trigger, "  pull_request:")
    assert "integration" not in code(pulls)


def test_a_pr_into_main_can_still_get_its_required_check() -> None:
    """Seen on the cutover PR itself (#1440): GitHub did not count "CI passed" from a run by
    hand on the PR's branch, so a PR into main with no run of its own could never merge, and
    the way back from the cutover would be shut."""
    trigger = block(CI, "on:")
    assert 'branches: [main, "release/**"]' in block(trigger, "  pull_request:")
    assert "workflow_dispatch:" in trigger  # how ci:full runs all of CI on a PR's branch
    assert "workflow_call:" in trigger  # how the full run on integration is this workflow


def test_dependabot_opens_its_prs_into_integration() -> None:
    config = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    assert config.count("package-ecosystem:") == 2
    assert config.count("    target-branch: integration") == 2


def test_a_dry_run_says_when_main_could_not_be_fast_forwarded_and_passes() -> None:
    """Until the cutover PRs still merge into main; a rehearsal run must not ask the owner."""
    promote = block(FULL, "  promote:")
    check = promote[promote.index("main can be fast-forwarded") :].split("- name:")[0]
    assert 'elif [ "$PROMOTE" = dry-run ]; then' in check
    assert check.index("elif") < check.index("exit 1")


def test_a_live_promotion_that_worked_closes_the_owners_issue() -> None:
    promote = block(FULL, "  promote:")
    done = promote[promote.index("Close the owner's issue") :].split("- name:")[0]
    assert "env.PROMOTE == 'live'" in done
    assert "integration_report.py --promotion done" in done
    # main has moved by then: trouble here is not a promotion that failed
    assert "continue-on-error: true" in done


def test_a_failed_promotion_asks_the_owner_once() -> None:
    promote = block(FULL, "  promote:")
    failed = promote[promote.index("Ask the owner to look") :]
    assert "if: failure()" in failed
    assert "integration_report.py --promotion failed" in failed


def test_a_promotion_closes_the_issues_its_commits_name_only_after_main_moved() -> None:
    """The App's push closes no issue (#1562). The step reads the old main as the push step
    saw it and runs only when that step pushed: not in a dry run, not after a refused push,
    not when main was at the commit already."""
    promote = block(FULL, "  promote:")
    push = promote[promote.index("Move main to this commit") :].split("- name:")[0]
    assert "        id: move" in push
    script = push.split("run: |")[1]
    assert script.index('echo "from=$(git rev-parse origin/main)" >> "$GITHUB_OUTPUT"') < (
        script.index("git push")
    )
    # said only after the push went through, and never on the way out for "nothing to move"
    assert script.index("git push") < script.index('echo "moved=true" >> "$GITHUB_OUTPUT"')
    assert script.index("exit 0") < script.index("git push")
    close = promote[promote.index("Close the issues the promoted commits name") :]
    close = close.split("- name:")[0]
    assert promote.index("Move main to this commit") < promote.index(
        "Close the issues the promoted"
    )
    (condition,) = re.findall(r"^        if: (.+)$", close, re.M)
    assert condition == (
        "steps.allowed.outputs.promote == 'true' && env.PROMOTE == 'live'"
        " && steps.move.outputs.moved == 'true'"
    )
    assert "FROM: ${{ steps.move.outputs.from }}" in close
    assert "SHA: ${{ github.sha }}" in close
    assert "python3 -I .github/scripts/close_promoted.py" in close


def test_closing_the_issues_cannot_fail_a_promotion_and_holds_no_key() -> None:
    """main has moved by then. The job's own token closes issues with the right the job
    already has for the owner's issue; the App's token, which can push to main, is not
    widened and not handed to this step."""
    promote = block(FULL, "  promote:")
    close = promote[promote.index("Close the issues the promoted commits name") :]
    close = close.split("- name:")[0]
    assert "continue-on-error: true" in close
    assert "GH_TOKEN: ${{ github.token }}" in close
    assert "steps.app" not in close
    assert "secrets." not in close
    assert code(promote).count("steps.app.outputs.token") == 1
