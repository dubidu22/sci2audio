# The integration branch

How a change reaches `main` since the cutover (`docs/adr/0001-integration-branch.md`). `main` only moves when a full run on `integration` is green; agents merge into `integration` and nowhere else.

## A pull request

- Branch from `main`, the last state the full run passed. Work that needs a change merged but not yet promoted may branch from `integration`; a fix of a red `integration` always does.
- The PR targets `integration`. Write `Closes #N` in its body: the merge command carries it into the commit, and the issue closes when `main` moves, not at the merge.
- It waits for the gate only (`gate passed`: lint, layers, types, licences, security, the circuit breaker), a few minutes. The tests run after the merge.
- For a risky change, the label `ci:full` runs all of CI on the PR's branch first, as a run by hand: look at its result yourself, it is not among the PR's checks. After a new push, remove the label and add it again: only adding it starts a run.
- Merge with `uv run python scripts/merge_pr.py PR`. When it refuses, it says why; fix that, or where the reason is "only the owner merges" or "from a fork", tell Colin the PR is ready, with its number. Never merge any other way.
- A gate that is red only in its job `breaker` stays red after `integration` is green again: run that job again (`gh run rerun RUN --failed`), do not push an empty commit.
- A Dependabot security update opens into `main`, where nothing can merge: point it at `integration` (`gh pr edit N --base integration`).

## `risk:high`

- Two reviewer subagents that did not write the change review it (`/code-review`); the lead session posts each review as a comment on the PR (`gh pr comment`, not a PR review), answers the findings, and ends the comment with this as its last line:
  `<!-- independent-review sha=<the head commit, all 40 characters> reviewer=<a name without spaces> -->`
- The two comments carry two different reviewer names. A new push voids both: review again.

## What only Colin merges

- A PR into `release/*` (R1, R2), a PR from a fork, and a PR that changes `CLAUDE.md`, `.claude/`, `scripts/merge_pr.py`, `.github/scripts/breaker.py`, `.github/labeler.yml`, `.github/workflows/gate.yml` or `.github/workflows/integration.yml`: the rules agents work under and the files that decide what merges. This holds for a fix PR too.

## A red `integration`

- The report opens an `integration-red` issue (`ready-for-agent`) with a suspect window: the commits since `main`, one per merged PR.
- Take it: `git switch -c integration-fix/<name> origin/integration`, `git commit --allow-empty -m "..."`, `git push -u origin integration-fix/<name>`, then `uv run python scripts/claim_fix.py ISSUE --head integration-fix/<name>`. It opens a draft PR that is the claim. A refused claim means another agent has the fix: leave it.
- Find the commit by bisecting over the window with the failing tests (`.github/workflows/isolate.yml` for one system). Revert it; fix forward only when a one-line fix is plain from the log.
- Comment on the draft while you work: a draft with no commit or comment for 60 minutes may be taken over. Mark it ready (`gh pr ready`), wait for the gate, merge it with the merge command.
- The circuit breaker is open after a run that broke outside the tests, or after two red runs: then only a fix PR merges (label `integration-fix`, a line of its own `Fixes #N` naming an open `integration-red` issue). Every other PR waits.
- Not an agent's to fix: an issue labelled `ready-for-human` (a job got no runner, which for the macOS leg alone does not stop `main` from moving; `main` could not be moved), and a red `integration` with no `integration-red` issue. Tell Colin.
