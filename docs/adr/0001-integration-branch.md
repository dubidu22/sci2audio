---
status: accepted
---

# Agents merge into `integration`; `main` only moves to a commit the full run passed

A PR waited about 12 minutes for CI at the median (30 Nov 2026: 5.5 to 25 minutes over 22 runs; the full three-system run on `main` took 13 to 26), while agents finish and review work faster than that and up to 112 PRs merged in a day. So PRs now target a branch `integration`, guarded only by a gate of the checks that take about a minute (lint, layers, types, licences, security). The full run (Linux, macOS, Windows, Python 3.13, Chromium) runs on `integration` one at a time, each run covering every PR merged since the last, and a green run fast-forwards `main` to the commit it tested. `main` is therefore the last known-good state and new work always branches from it. Decided by Colin on 30 Nov 2026.

It took effect with the cutover (#1440).

This replaces the merge rule of D-580 as narrowed on 29 Nov 2026 (`docs/decisions/2026-11-29-1131.md`, `-2.md`) and the rule that Colin merges every PR.

## What was decided

- **Who merges.** An agent always merges into `integration`, through one merge script and never a bare `gh pr merge`. Only the promotion moves `main`; it is a fast-forward by a GitHub App that is the sole bypass actor on `main`'s ruleset. The App may write repository contents and workflow files and nothing else: without the second, GitHub refuses a push that changes a file under `.github/workflows`, and `main` could not move past a CI change. Colin has no standing bypass: every agent acts as his GitHub user, so his bypass would be theirs.
- **What stays Colin's.** He merges into `release/*`, every PR from a fork, and every PR that changes the rules and hooks agents work under (`CLAUDE.md`, `.claude/`) or a file that decides what merges and what moves `main` (the merge script, the breaker, the labeler, the gate and integration workflows): a PR that could change those on the gate alone could take every other check away. The merge script refuses them, a hook stops an agent's direct merge call and points to the script, and auto-merge is switched off for the repository.
- **Two rulesets on `main`.** A way past a ruleset is a way past every rule in it. So the rules against a forced push and a deletion, and linear history, stay in a ruleset nobody has a way past, the App included; a second ruleset restricts updates and names the App as the one way past that. The promotion can then only ever move `main` forward.
- **Issues close when `main` moves.** GitHub ignores a PR's closing words when it targets a branch other than the default one. The merge script writes `Closes #N` into the squash commit, which closes the issue once that commit reaches `main`.
- **CI on a PR.** A PR into `integration` gets the gate; all of CI runs on it only when it carries the label `ci:full`, a choice for a risky change and no merge condition. CI still runs on PRs and pushes for `release/*`, and on a PR into `main`, which after the cutover only exists on the way back from it: GitHub counts a required check only from a run the PR itself starts, not from a run by hand on its branch (seen on the cutover PR).
- **`risk:high`.** Such a PR gets the gate only, plus two reviews by reviewer agents that did not write it, recorded as comments by the owner's account that end with a marker naming the head commit, one review per comment; a new push voids them. On one GitHub account this proves the reviews were recorded for that commit, not who wrote them.
- **Fork PRs** are reviewed, fixed and merged by Colin only. The gate runs on `pull_request`, never `pull_request_target`, with a read-only token and no secrets; the App's key lives in an environment limited to `integration`.
- **Red `integration`.** Each failing test gets one issue (`integration-red`, `ready-for-agent`), found again on a later red run; an outage gets one umbrella issue. The outage cases are a failure outside the tests, more than 10 failing tests, or a test job that failed without naming a test. Each issue lists the suspect window, the commits since `main`. The remedy is to revert the commit found by bisecting; a fix forward only when a one-line fix is plain. A green run closes the issues and any open fix PR. These issues are the one case where `ready-for-agent` is set without Colin.
- **One fix agent at a time.** The claim is a draft PR labelled `integration-fix` from a branch named `integration-fix/...`; a draft untouched for 60 minutes may be taken over, and of two claims made at once the higher-numbered gives way.
- **Circuit breaker.** After a run that broke outside the tests, or two red runs in a row, only a fix PR linked to an open `integration-red` issue may merge, until the next green run. The state is read from the finished runs each time and stored nowhere, so it cannot stick open. The merge script reads it again at the moment of merging. In the gate a fix PR is known by its label or, for a branch of this repository, by its name `integration-fix/...`: labels start no gate run and a label can reach a new PR after it opens. A fork's branch name does not count. The merge script needs the label and the open issue either way.
- **Flakes.** In the full run a failed test is tried once more inside pytest (`pytest-rerunfailures`); the plugin is loaded for that run only, and a full run is never rerun, because a rerun turns a finished run back into a running one and the breaker reads finished runs. A test that passed on its second try is noted in one standing issue, which feeds the quarantine rule (D-374). Nothing else reruns tests, so flakes stay visible everywhere else.
- **A job that got no runner is no failure of the code.** GitHub sometimes gives a job up without starting it (in the rehearsal, the macOS leg of three runs out of seven). Such a run is not green and promotes nothing, since a system went untested; but it does not count toward the breaker, and Colin gets one `ready-for-human` issue with no suspect window instead of a fix agent being sent to bisect innocent commits. Decided by Colin on 30 Nov 2026.
- **A failed `report` or `promote` job does not open the breaker.** Neither says anything about the code: `integration` is as good as it was. A failed promotion is retried by the next green run, which fast-forwards past it; the promote job opens a `ready-for-human` issue so Colin looks when `main` cannot be fast-forwarded.
- **Releases.** `release/*` keeps its ruleset and steps R1 and R2. R3 becomes cherry-pick PRs into `integration`: under squash merging a forward-merge loses its merge parent, and later hotfixes would replay as conflicts.
- **No moving tag, no second run.** `main` itself records the last green commit, and CI no longer runs on a push to `main`, which would repeat the run that just passed on the same commit. CodeQL still runs on pushes to `main`, so code scanning keeps its baseline on the default branch.

## Considered options

- **GitHub's merge queue**: not offered for a repository on a personal account.
- **Keep PRs on `main` and speed the PR run up**: the Linux run was already sharded three ways; the wait is runner time, not waste.
- **Rerun failed jobs in Actions for flakes**: rejected for the reason under Flakes.
- **Store the breaker state in a repository variable**: needs a write token in the gate and can stick open.

## Consequences

- A failing test is found after its PR merged, not before. `main` is protected from it; `integration` is not, and the cost is a bisection over the suspect window.
- A wrong golden file can reach `integration` on review alone. The full run and the corpus comparison still stand before `main`.
- Going back means reverting the cutover PR and reopening `main`'s ruleset to PRs.
