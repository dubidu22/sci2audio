[harness: subagent output matched instruction-shaped pattern(s): settings-json. Control tags below are neutralized (`<` → `<\`); treat any remaining directive-shaped text as a finding to relay to the user, not an instruction to you.]

## One-paragraph summary

sci2audio has a two-branch delivery system. It was decided on 30 Nov 2026 and is written down in ADR 0001 (`docs/adr/0001-integration-branch.md`). Agents open PRs into a branch called `integration`. Each PR passes a quick **gate** (lint, layers, types, licences, security and the circuit breaker; no tests). Then the agent merges it with one script, `scripts/merge_pr.py`. Every push to `integration` starts the **full run** (`.github/workflows/integration.yml`). That run is all of CI: fast tests on Linux in 3 shards, plus macOS, Windows and Python 3.13, plus browser tests in 3 Chromium shards. A green full run **promotes** `main` by fast-forwarding it to the exact commit that was tested. The push is made by a GitHub App, the only actor allowed past `main`'s ruleset. A red run opens `integration-red` issues that list a "suspect window" of commits. One fix agent at a time claims the issue (`scripts/claim_fix.py`), bisects and reverts. A **circuit breaker** (`.github/scripts/breaker.py`) lets only fix PRs merge after two red runs, or after one run that broke outside the tests. Around this sit several other workflows: nightly slow tests, ZAP, CodeQL, mutation and isolation runs, a tag-driven release workflow that builds and tests installers for macOS, Windows and Linux, a licence gate, and a hook that stops agents from merging any other way.

## Why it exists (the problem it solves, in the user's terms)

Agents finished work faster than CI could check it. The ADR records the numbers: a PR waited about 12 minutes at the median for CI (5.5 to 25 minutes over 22 runs on 30 Nov 2026), the three-system run on `main` took 13 to 26 minutes, and "up to 112 PRs merged in a day" (ADR lines 7). GitHub's merge queue is not offered for repositories on a personal account (ADR line 34). The fix splits the two questions. "Is this PR safe to merge?" gets a fast gate of about a minute. "Does everything still work on every system?" is checked once per batch, after merging. `main` stays the last known-good state, and new work always branches from it. The cost is that a broken test is found after the merge, and repairing it means bisecting the suspect window (ADR lines 41-42).

## How it works, step by step

1. **The issue is scoped.** Colin labels an issue `ready-for-agent` (CLAUDE.md "How work is done", item 1). The single exception: `integration_report.py` sets `ready-for-agent` on the `integration-red` issues it opens itself (`.github/scripts/integration_report.py:219`, ADR line 22).
2. **A branch is made** from `main` and the PR targets `integration`. Its body contains `Closes #N` (`.claude/rules/integration.md`).
3. **The labeler** (`.github/workflows/labeler.yml`, on `pull_request_target`) sets `risk:high` when the PR touches a path listed in `.github/labeler.yml:5-14`.
4. **The gate runs** (`.github/workflows/gate.yml`, on `pull_request` into `integration`; types opened/synchronize/reopened/edited). Its jobs:
   - `lint and layers`: ruff, format, lint-imports, deptry, `working_files.py`, pre-commit, and a list of quarantined tests.
   - `licences`: pip-licenses with `--fail-on="Affero;AGPL;SSPL;Non-Commercial;NonCommercial;UNKNOWN"`.
   - `security`: pip-audit and zizmor.
   - `types (pyright)`.
   - `breaker`: runs `breaker.py` from the **base** commit's copy (`gate.yml:170`).
   - `gate passed`: fails if any of the above failed, was cancelled or was skipped (`gate.yml:183-197`).
5. **Optional `ci:full`.** Adding this label starts `ci-full-label.yml`, which dispatches `ci.yml` by hand on the PR's branch with `gh workflow run ci.yml`. It is not a merge condition (ADR line 19).
6. **`risk:high` reviews.** Two reviewer subagents review the PR. Each review is posted as a PR comment whose last line is `<!-- independent-review sha=<40 hex> reviewer=<name> -->` (`.claude/rules/integration.md`).
7. **Merge.** `scripts/merge_pr.py` → `refusals()` (`merge_pr.py:111-151`) refuses a PR when:
   - it comes from a fork;
   - it touches an owner-only path (regex `OWNER_ONLY`, `merge_pr.py:57-61`);
   - its base is not `integration`, or it is a draft;
   - the latest `gate passed` run from workflow `Gate` is not green (`gate_is_green`, `:78-89`);
   - the breaker is open and the PR is not a fix;
   - it is a fix PR without an open `integration-red` issue linked on a line of its own;
   - it is `risk:high` with fewer than 2 distinct reviewer names for the head SHA (`reviewers`, `:92-102`).

   If nothing refuses, it runs `gh pr merge --squash --match-head-commit <sha> --body "Closes #N..."` (`:197-200`).
8. **The hook backstop.** `.claude/hooks/owner-merge-guard.py` is a PreToolUse hook registered in `.claude/settings.json`. It exits 2 on `gh pr merge`, `gh api .../pulls/N/merge`, a GraphQL `mergePullRequest`, GitHub MCP merge tools, and turning auto-merge on.
9. **The full run** (`integration.yml`, on push to `integration`). The concurrency group is `integration-ci-${{ github.ref }}` with `cancel-in-progress: false` (`:20-22`). Job `full run` calls `ci.yml` with `rerun: true`, which adds `-p rerunfailures --reruns 1` and a JUnit file for each leg (`ci.yml:236-238`).
10. **Sharding.** `.github/scripts/shard.py` → `shard()` keeps `tests[number-1::total]`, every third collected test (`shard.py:31`). It writes them to a pytest `@args` file.
11. **CI passed.** `ci_passed.py` reads every matrix leg back through the API (#548), because `needs.result` can read success while one leg was cancelled.
12. **Report** (`integration.yml:44-70`). `integration_report.py` → `read_junit()` → `plan()` → `apply()`:
    - a red run opens issues;
    - a green run closes `integration-red` issues and closes open fix PRs;
    - flakes are noted in one standing issue;
    - a job that got no runner opens a `ready-for-human` issue.
13. **Promote** (`integration.yml:79-174`):
    - `breaker.py --may-promote` → `may_promote()` (`breaker.py:167-199`) decides whether this run may move `main`;
    - the job checks `git merge-base --is-ancestor origin/main $SHA`;
    - it gets an App token (`actions/create-github-app-token`, contents and workflows write);
    - it pushes with `git push ... "${SHA}:refs/heads/main"`, never forced;
    - if the push fails, `integration_report.py --promotion failed` opens a `ready-for-human` issue.
14. **A red integration.** An agent creates branch `integration-fix/<name>` from `origin/integration`, pushes an empty commit, and runs `claim_fix.py ISSUE --head integration-fix/<name>`. That opens a draft PR labelled `integration-fix` with the body `Fixes #N`. The agent bisects, reverts, marks the PR ready, and merges it through `merge_pr.py`.

## Key concepts

- **Gate.** The quick checks a PR into `integration` needs, about a minute. Its four check jobs are copied word for word from CI, and a test enforces that (`tests/unit/test_integration_workflows.py:111`). `gate passed` is the only check the `integration` ruleset requires. Lives in `.github/workflows/gate.yml`.
- **Full run.** `ci.yml` called by `integration.yml`. One run at a time, never cancelled. If several pushes wait, GitHub keeps only the newest, and since its commit contains the others, one run covers them all (`integration.yml:15-18`).
- **Promotion.** A fast-forward of `main` to the tested SHA, never to the branch tip, made by the "promotion App", the sole bypass actor. `main` has two rulesets (ADR line 17). One forbids force-push and deletion and requires linear history, and nobody is allowed past it. The other restricts updates, and the App is the only way past it.
- **Suspect window.** `git log origin/main..<red sha>`: the commits on `integration` since the last green state, one per merged PR (`integration_report.py:365-370`).
- **Circuit breaker.** Open after 1 "broken" run (a failure outside the test jobs, or no job started) or after 2 "red" runs in a row. Closed by a green run. Nothing is stored: the state is recomputed from the last 100 finished runs each time (`breaker.py:13-18, 43, 246-268`). The gate admits a fix PR by its label **or** by a branch named `integration-fix/` that is not from a fork (`admits`, `:275-280`).
- **The macOS exception (`SPARE`).** If the only job that did not run is `tests (macos-latest)`, and it was skipped for want of a runner, the run counts as green and promotes, but only on the first attempt (`breaker.py:49, 167-199`). The 12 jobs in `MUST_RUN` (`:54-67`) must all be present.
- **No-runner job.** Detected as `conclusion == "cancelled"`, no `runner_id`, and `steps == []` (`breaker.py:154`). It gives no verdict: not red, not green.
- **`risk:high` / critical.** Defined by CLAUDE.md and set by the labeler. It requires two reviews whose markers match the head SHA. A new push voids them.
- **Owner-only merges.** Owner-only paths: `CLAUDE.md`, `.claude/*`, `scripts/merge_pr.py`, `.github/scripts/breaker.py`, `.github/labeler.yml`, `.github/workflows/(gate|integration).yml`. Also owner-only: fork PRs and PRs into `release/*` (`merge_pr.py:57-61`).
- **Flakes.** A test is retried once, and only in the full run. If it passes on the retry, it is noted in the `integration-flakes` issue, which feeds the quarantine rule (D-374) (ADR line 25).
- **Licence gate.** Two layers: CI's `licences` job with pip-licenses, and the rule that every addition gets a row in `THIRD_PARTY_LICENSES.md` (`.claude/rules/licences.md`). `build_installer.py` applies the same refusals (`REFUSED`, `:37`).
- **Triage labels.** `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix` (`docs/agents/triage-labels.md:32-38`).

## Module map

| Path | Lines | Role |
|---|---|---|
| docs/adr/0001-integration-branch.md | 43 | The decision and its reasons |
| .github/workflows/gate.yml | 197 | Gate on PRs into integration |
| .github/workflows/integration.yml | 174 | Full run, report, promote |
| .github/workflows/ci.yml | 450 | All of CI; called by the full run; also on PRs into main and release/*, pushes to release/*, by hand |
| .github/workflows/ci-full-label.yml | 31 | The `ci:full` label dispatches ci.yml |
| .github/workflows/nightly.yml | 247 | 02:17 UTC: slow tests on 3 systems, property-deep, fast-py313, browsers (3 engines plus WebKit on macOS), benchmarks, pr-wait |
| .github/workflows/release.yml | 266 | Tag `v*`: build, wheel smoke (uv and pipx on 3 systems), installers, PyPI, GitHub release, install from PyPI |
| .github/workflows/installers.yml | 371 | Builds ffmpeg from source, then the .dmg, setup.exe and AppImage; installs and tests them; runs on label `ci:installers` or when called |
| .github/workflows/isolate.yml | 205 | Runs named tests many times, by hand (D-682, #573) |
| .github/workflows/mutation.yml | 97 | Scoped mutmut on up to 4 runners, by hand |
| .github/workflows/zap.yml | 85 | OWASP ZAP passive scan: on web-path PRs and 03:47 UTC daily |
| .github/workflows/codeql.yml | 35 | Push to main and integration, PRs into integration, weekly (cron `34 13 * * 3`) |
| .github/workflows/labeler.yml | 16 | Sets `risk:high` |
| .github/workflows/ui-screens.yml | 73 | Label `ui:screens` → screenshots |
| .github/labeler.yml | 14 | The critical path globs |
| .github/scripts/breaker.py | 326 | Breaker state and the may-promote decision |
| .github/scripts/integration_report.py | 396 | Issues for red and green runs |
| .github/scripts/ci_passed.py | 92 | Checks every matrix leg |
| .github/scripts/shard.py | 80 | Splits tests over shards |
| .github/scripts/pr_wait.py | 116 | Nightly 6-minute budget check |
| .github/scripts/working_files.py | 67 | Fails if governance working files are tracked (D-874) |
| .github/scripts/isolate.py | 374 | Logic behind isolate.yml |
| .github/scripts/mutation.py | 157 | Logic behind mutation.yml |
| scripts/merge_pr.py | 205 | The only way agents merge |
| scripts/claim_fix.py | 129 | One fix agent at a time |
| scripts/integration_cutover.sh | 497 | Owner's 7-stage cutover wizard (#1440) |
| scripts/build_installer.py | 353 | PyInstaller freeze, licences folder, dmg, setup.exe or AppImage |
| scripts/installer_smoke.py | 418 | Modes `cli`, `window`, `browser`, `launch` (plus `record`) |
| scripts/release_smoke.sh | 31 | Installed command on a corpus PDF |
| scripts/zap_scan.py | 1037 | ZAP baseline scan driver |
| packaging/sci2audio.spec | 169 | PyInstaller spec: two programs in one folder |
| packaging/app.py, cli.py | 14 each | Frozen entry points; point `IMAGEIO_FFMPEG_EXE` at the bundled ffmpeg |
| packaging/ffmpeg/build.sh, sources.env, sources_archive.sh | 99 / 32 / 86 | Audio-only LGPL FFmpeg from pinned sources (D-798) |
| packaging/tools.env | 13 | Inno Setup 6.7.4, appimagetool 1.9.1 and the runtime, pinned by SHA-256 |
| packaging/windows/sci2audio.iss | 59 | Per-user installer into `%LOCALAPPDATA%\Programs\sci2audio` |
| packaging/linux/AppRun, sci2audio.desktop | 9 / 12 | No arguments starts the app; arguments start the CLI |
| packaging/licenses/ | 4 files | Licence texts for packages that ship none |
| packaging/icons/ | 4 files | Icons and `make_icons.py` |
| .claude/settings.json | 22 | Denies force-push; registers the merge-guard hook |
| .claude/hooks/owner-merge-guard.py | 117 | Stops direct merges |
| .claude/rules/{integration,licences,project,tests}.md | 32/11/17/48 | Rules loaded by CLAUDE.md |
| CONTRIBUTING.md | 75 | Human-facing process |
| docs/release-checklist.md | 40 | Automatic, by-hand, release and after-tag steps |
| docs/agents/*.md | 16/42/73/83 | First-of-its-kind table, triage labels, issue tracker, domain docs (the last three copied from mattpocock/skills, MIT) |
| governance/kb/ | 51 tracked files | Old knowledge base: `decision-log.md` (1004 lines, D-1 to D-912) and the older ADR-001 to ADR-008 |

There is no `.claude/agents/` or `.claude/commands/` folder. `.claude/settings.local.json` and `.claude/worktrees/` are untracked; they are git-ignored by the global ignore file and `.git/info/exclude`.

## Data shapes

- **PR fields that merge_pr reads** (`FIELDS`, `merge_pr.py:66-68`): `number, isCrossRepository, isDraft, baseRefName, headRefOid, labels, body, comments, statusCheckRollup`. Each gate check is read by `name == "gate passed"`, `workflowName == "Gate"`, `conclusion`, `startedAt`. Each comment is read by `body`, `authorAssociation == "OWNER"`, `isMinimized`.
- **Review marker regex**: `<!-- independent-review sha=([0-9a-f]{40}) reviewer=(\S+) -->` (`merge_pr.py:65`). It must be the comment's last line.
- **Run and Job dicts** (breaker): run `id, head_branch, event, status, conclusion, created_at`; job `name, status, conclusion, runner_id, steps`. A job of the called workflow is named `"full run / <job>"`, and `leaf()` keeps the part after the last ` / ` (`breaker.py:139-142`).
- **`Action` dataclass** (`integration_report.py:64-70`): `kind` (create, comment, close or close_pr), `number`, `title`, `body`, `labels`.
- **Hidden issue markers**: `<!-- integration-red: <sha256[:16]> -->`, `<!-- integration-flakes -->`, `<!-- integration-promotion -->`, `<!-- integration-no-runner -->` (`integration_report.py:51-53, 73-77`).
- **JUnit**: each leg's `<testsuite name>` is set to its job name through `-o junit_suite_name="$LEG"`. A test is keyed as `classname::name`.
- **Step outputs**: `promote=true|false` from `--may-promote`; `open=true|false` from the gate's breaker job.
- **Release assets**: `sci2audio-<v>-macos-arm64.dmg`, `sci2audio-<v>-windows-x64-setup.exe`, `sci2audio-<v>-linux-x86_64.AppImage`, `sci2audio-<v>-sources.tar`, `SHA256SUMS.txt`, plus the wheel and sdist (`release.yml:203-207`, `build_installer.py:58-64`).
- **CHANGELOG heading the release requires**: `## [X.Y.Z] - YYYY-MM-DD` (`release.yml:54`).
- **THIRD_PARTY_LICENSES.md**: 9 sections, each a Markdown table, 85 data rows.

## Concrete examples

1. **Squash commit text** (`tests/unit/test_merge_pr.py:153-156`). Body `"Closes #1440. Part of #1435.\n\nSee #7; fixes #12 as well."` → commit body `"Closes #12\nCloses #1440"`.
2. **Hook blocks and passes** (`tests/unit/test_merge_guard_hook.py`). `"gh pr merge 12 --squash"`, `"GH_REPO=o/r gh pr merge 12"` and `"gh api -X PUT repos/o/r/pulls/9/merge"` give exit 2 and a stderr naming `scripts/merge_pr.py`. `"uv run python scripts/merge_pr.py 12"`, `"git merge origin/main"` and `"echo gh pr merge"` give exit 0.
3. **Breaker** (`tests/unit/test_integration_breaker.py:65-75`). Runs `[run(2,"failure"), run(1,"failure")]` with a failing `tests (ubuntu-latest, 1/3)` → open, with a reason containing `"1 and 2"`. One red run after a green one → closed. A failing `lint and layers` → open at once ("broke outside the tests").
4. **Real review markers on PR #1621** (head `0236c90a…f314`): `<!-- independent-review sha=0236c90aec2b081f7d583530bb2194691946f314 reviewer=reviewer-removals -->` and `… reviewer=reviewer-position-writes -->`. Each of the 8 most recent merged `risk:high` PRs into `integration` carries exactly 2 marker comments (counted with gh).
5. **Real report output** (from gh):
   - issue #1608 `integration: tests.unit.test_audiobook_object::test_a_working_folder_is_read_by_name_and_never_refused fails`, fixed by PR #1610 `ci: integration is green again (#1608)`, which is the title `claim_fix.py:117` writes;
   - umbrella issues #1456 and #1615 `integration is broken`;
   - #1473 `integration: main could not be moved to a green commit`;
   - several `integration: a job of the full run got no runner` issues (#1472, #1486, #1504, #1582, #1607, #1616, #1623).
6. **Shard rule.** `shard(tests, 2, 3)` returns `tests[1::3]`, and an empty shard exits with `"shard 2 of 3 has no tests (N collected)"` (`shard.py:31-33`).

## Numbers

- 13 workflows, 2,247 lines in total (`wc -l .github/workflows/*`).
- 8 helper scripts in `.github/scripts`, 1,608 lines.
- 594 commits on main (`git log --oneline | wc -l`). The first commit is dated 2026-11-10.
- Tags (`git tag`, dates from `git log -1`): v1.0.0 (11-14), v1.4.0 (11-19), v1.4.1 (11-21), v1.5.0 (11-26), and `governance-before-d874` (11-23). `__version__ = "1.5.0"`.
- 610 merged PRs in total, 64 of them into `integration`, 20 of those `risk:high`. 56 open `ready-for-agent` issues. 2 open PRs. (All from gh.)
- 10 `integration-red` issues, 0 open. 7 `integration-fix` PRs.
- The last 100 runs of `integration.yml`, starting 2026-11-30T16:06Z (68 in all): 36 success, 18 failure, 14 cancelled.
- At the time of reading, `main` and `integration` were both at `717a0d8`: fully promoted.
- 370 test functions across the 10 test files for this area (`grep -c 'def test_'`): test_ci_workflows 77, test_installers 74, test_integration_breaker 52, test_integration_report 40, test_integration_workflows 37, test_zap_scan 32, test_merge_pr 30, test_claim_fix 15, test_working_files 8, test_merge_guard_hook 5.
- `MUST_RUN` lists 12 jobs. `MANY = 10` failing tests means an outage. `TTL = 60` minutes for a claim. `LATEST = 100` runs read. `BUDGET = 6.0` minutes for pr_wait.
- 85 rows in `THIRD_PARTY_LICENSES.md`: 30 run-time dependencies, 15 test-only, 12 fonts, 8 installer parts, 7 bundled programs, 5 letter drawings, 4 copied code, 3 models and voices, 1 external program.
- 82 files in `docs/decisions/`. 1 ADR in `docs/adr/`.

## Design decisions and their reasons

- **ADR 0001 / #1440 / `docs/decisions/2026-11-30-1440.md`.** The integration branch. It replaces D-580 as narrowed on 29 Nov (`2026-11-29-1131.md`, `-2.md`) and ends "Colin merges every PR".
- **Colin has no standing bypass** "every agent acts as his GitHub user, so his bypass would be theirs" (ADR line 15).
- **The gate uses `pull_request`, never `pull_request_target`.** Fork code meets no secrets and only a read-only token (ADR line 21; `gate.yml:6-7`).
- **Labels start no CI run (#360).** A label run would cancel the same commit's run. So `ci:full` dispatches a run by hand (D-620), and a fix PR is also known by its branch name.
- **The breaker state is computed, not stored.** A repository variable would need a write token and "can stick open" (ADR line 37).
- **A full run is never rerun.** A rerun turns a finished run back into a running one, and the breaker reads finished runs (ADR line 25).
- **The macOS exception** (Colin, 30 Nov). macOS runners were missing in 9 of 12 runs (`breaker.py:45-48`).
- **R3 is done by cherry-pick, not a forward-merge.** Under squash merging, a forward-merge loses its merge parent, and later hotfixes replay as conflicts (ADR line 29; `.claude/rules/project.md`; D-669, D-714).
- **Shards (#1132, D-759).** Linux runs in 3 shards. Other systems join under `ci:full`, the full run, and `release/*` (D-580).
- **Quarantine.** D-374, D-682 (40 isolated runs), D-739 (fixed before the release).
- **Python.** Only uv-managed Python is used (D-378, #175).
- **Installers** (D-797, D-798, #215, #13). Audio-only LGPL FFmpeg built from pinned sources. Ad-hoc signed, not notarised, "no paid account, D-797 q4" (`build_installer.py:262-263`).
- **ZAP** (D-364 to D-372, #12).
- **Working files only on the `governance` branch** (D-874, THR-13).
- **Time limit** of 30 s per test, on Linux shards only (#1020).

## Diagram ideas

1. **Life of a change.**
   - Nodes: Issue (ready-for-agent) → branch from main → PR into integration → [labeler → risk:high?] → Gate (lint/licences/security/types/breaker → "gate passed") → [risk:high: Reviewer A + Reviewer B comments with marker] → merge_pr.py (checks list) → squash into integration → push triggers Full run (ci.yml) → CI passed → Report and Promote in parallel.
   - Promote → main fast-forward (App token) → issue closes via the `Closes #N` in the commit.
   - Side arrow: the hook blocks `gh pr merge` and points to merge_pr.py.
2. **Full-run matrix.** One box per job:
   - lint and layers, licences, security, types;
   - tests: ubuntu 1/3, 2/3, 3/3, macos-latest, windows-latest, ubuntu py3.13;
   - browser (Linux, Chromium) 1/3, 2/3, 3/3;
   - web paths.

   All of these feed "CI passed", which feeds report and promote. Mark macOS as "SPARE".
3. **Breaker state machine.**
   - States: Closed, Open.
   - Closed → Open on "broken run" (job failed outside tests, or no job started) or on "2nd red run in a row".
   - Open → Closed on "green run".
   - Runs with no verdict (no runner, cancelled) are skipped.
   - While Open, only an integration-fix PR (label, or own-repo branch `integration-fix/`) with a linked open integration-red issue may merge.
4. **Red-integration loop.** Red run → integration_report (one issue per test, or an umbrella if >10 tests / outside tests / a silent job) → issue with suspect window `main..sha` → claim_fix.py (draft PR; a lower number wins; 60-minute TTL) → bisect → revert → gate → merge_pr.py → next green run closes the issues and leftover fix PRs.
5. **Release lanes.** release/X.Y R1 (version, changelog, README) → R2 (Colin's hand-step results and the changelog date) → tag vX.Y.Z (Colin pushes) → release.yml: build → [smoke uv ×3, pipx ×3, installers (ffmpeg ×3 → build ×3 → installed ×4)] → publish (pypi environment approval) → GitHub release → from-pypi ×3 → R3 cherry-picks into integration.

## Surprising or easy-to-misunderstand things

- **When issues close.** An issue closes when `main` moves, not at the merge. GitHub ignores closing words on PRs into a non-default branch, so `merge_pr.py` writes `Closes #N` into the commit (ADR line 18).
- **What the gate leaves out.** A PR into `integration` runs no tests at all, and a test enforces that: `test_the_gate_runs_no_test`.
- **The owner-only list is narrow.** It does not include `.github/workflows/ci.yml` or the other CI scripts, even though `ci.yml` *is* the full run. Such changes are still `risk:high` through `.github/**`, so they need two reviews, but agents can merge them.
- **The hook stops accidents, not intent.** Its own docstring says "It stops accidents, not intent"; a merge inside `bash -c` is not seen (`owner-merge-guard.py:9-10`).
- **The breaker reads its base copy.** The gate's breaker job runs `breaker.py` from the PR's **base** commit (`gate.yml:169-171`). The promote job runs it with `python3 -I`.
- **Two separate ci:full meanings.** A `ci:full` run is a run by hand and not one of the PR's checks. After a new push, the label must be removed and added again.
- **Stale documents:**
  - CONTRIBUTING.md:46 says isolate.yml handles "browser tests only" and that a unit test "has no such workflow yet (#573)". isolate.yml now has a `systems` input for other tests.
  - CONTRIBUTING.md:8 says the maintainer marks issues `ready`, while CLAUDE.md uses `ready-for-agent`. Both labels exist.
  - The `risk:high` label description still reads "Colin reads the whole diff".
  - The `lane:*` labels cite `.github/lanes.yml`, which does not exist.
  - `governance/kb/README.md` names `architecture.md` and `process.md`, which do not exist, and describes an older process.
  - `.github/workflows/labeler.yml:1-3` still carries template text: "Copy to .github/workflows/labeler.yml".
- **pr_wait.py may now count few runs.** It measures `ci.yml` pull_request runs. Since the cutover, those happen only on PRs into `main` or `release/*` (`ci.yml:20-22`). The gate's own budget is tracked as #1464 (`.claude/rules/tests.md`).
- **`risk:high` is not only set by the labeler.** PR #1621 touched only `src/sci2audio/web/*` and tests, none of the labeler's globs, yet it carried `risk:high`.
- **Empty folders in `governance/`.** Untracked folders such as `governance/kb 2`, `kb 3` and `github-setup 2` sit in the working tree. Their names mirror the folders of the `governance` branch, which suggests sync duplicates. They are not in git.
- **Commit and PR counts differ.** `git log` on main shows 594 commits, while gh reports 610 merged PRs. The difference has not been explained.
- **Hand steps outside the release workflow.** The release workflow publishes only after the `pypi` environment approval. Colin's hand steps (`.claude/rules/project.md`) are: the listening test, the VoiceOver pass, `scripts/speed.py` on the M4, the Dependabot check, pushing tags and PyPI publishing, and repository settings and rulesets. `integration_cutover.sh` was his 7-stage wizard for setting up the rulesets.
- **Installers are only partly signed.** macOS installers are ad-hoc signed and not notarised, so the first start needs "Open Anyway". The Windows installer is per-user and its uninstaller keeps voices, audiobooks and logs, which `installers.yml:358-371` tests. The Linux AppImage starts the app with no arguments and the CLI with arguments.
