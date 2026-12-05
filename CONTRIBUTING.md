# Contributing

Thank you for helping. sci2audio is built by one maintainer with the help of AI coding agents, so the process is deliberately simple and strict.

## How work flows

1. Every change starts as an Issue with acceptance criteria. Use the templates.
2. The maintainer marks Issues `ready`. Please wait for that before starting larger work.
3. One Issue, one branch, one pull request. Keep it small.
4. Open your pull request against the branch **`integration`**, from a branch that starts at `main`. It can be merged when the check **gate passed** is green on its head; it need not be up to date. The tests run after the merge, on Linux, macOS and Windows, and `main` only moves to a commit that passed them (`docs/adr/0001-integration-branch.md`). A pull request into a `release/*` branch is brought up to date and needs the check **CI passed**.

### What CI runs

On a pull request into `integration`, the gate runs lint, layers, types, licences and security, and checks that `integration` is not broken. Its budget is 3 minutes to **gate passed**, judged on the median of the last 20 pull requests; above it the nightly job "pull-request wait (budget 3 min)" goes red and a person opens a speed issue. Everything else runs after the merge, in the full run on `integration`: the fast tests on Linux (three shards), macOS and Windows and on Python 3.13, and the browser tests with Chromium (three shards). A test that fails there is repaired or its change reverted before `main` moves. The label **`ci:full`** runs all of that on your pull request before it merges, as a run of CI by hand on the PR's branch (the workflow "CI on all three systems"); after a new push, remove the label and add it again to run it once more. Other labels start no run. A pull request into a `release/*` branch runs CI on Linux on every push, and on all three systems with `ci:full`.

## Before you open a pull request

```bash
uv sync
uv run ruff check && uv run ruff format --check
uv run lint-imports
uv run deptry src
uv run pytest -m "not slow and not benchmark and not browser"
uv run playwright install chromium   # once, for the browser tests
uv run pytest -m browser
```

On macOS, keep your clone outside the folders iCloud syncs; the README's [Development](README.md#development) section says why and how to recover.

Which tests a change needs is described in `.claude/rules/tests.md` (it applies to people too). Before a release, follow `docs/release-checklist.md`.

To add a text rule without changing sci2audio, write a text-step plugin: `docs/plugins.md` shows how, and how to run the conformance suite (`sci2audio.testing`) against your step or voice engine.

To see how fast sci2audio speaks on your machine, run `uv run python scripts/speed.py` after `uv run sci2audio voices download` (`--quick` for a short run, `--help` for the options); `docs/baseline.md` holds the numbers measured so far and the performance budget.

For a change to the server or the interface, the "ZAP baseline scan" workflow runs OWASP ZAP against the local server on your PR (#12). To run it yourself you need Docker (on macOS and Windows: Docker Desktop 4.34 or later with host networking turned on): `uv run python scripts/zap_scan.py`. It writes `zap-out/zap-summary.md`; a Low alert that is fine here goes into `scripts/zap/accepted.toml` with a reason and a decision, a High or Medium one is fixed. A red nightly run of the workflow gets an Issue, opened by hand.

Install the pre-commit hooks once with `uv run pre-commit install`; they run ruff, the layer rules (`lint-imports`) and a secret scan before each commit.

### Quarantine

A test that fails twice in CI without a code cause is quarantined the same day, with an Issue that tracks its fix (D-374). A test whose failure has a known code cause stays live and gets fixed (#161). Failures under local load, such as several worktrees running tests at once, do not count; only CI failures do.

Mark the test `@pytest.mark.quarantined(issue=N, reason="...")`. The optional `platform="win32"` (a `sys.platform` value) limits the skip to one system, and `browser="webkit"` to one browser of the browser tests; on any other test, `browser=` skips nothing. A marker without a positive issue number or a reason, with any other keyword, or with an unknown browser stops the run at collection. `uv run pytest -m quarantined --collect-only -q` lists the quarantined tests; `uv run pytest --run-quarantined` runs them too.

Run the test alone 40 or more times (per browser for a browser test) and record the result in its Issue (D-682). The "Isolation runs" workflow (`.github/workflows/isolate.yml`) does this for browser tests only; a unit test has no such workflow yet (#573) and needs a scratch branch. Every quarantined test is fixed before the next release (D-739); `docs/release-checklist.md` checks that none is left.

## Rules that matter most

- **Licences:** anything you add (a dependency, code, a model, a voice, a sample text) must have a compatible licence, listed in `THIRD_PARTY_LICENSES.md` or `tests/corpus/LICENSES.md`. See `.claude/rules/licences.md`.
- **Privacy:** no network call the user has not started or turned on: the voice download, the update check and the AI chooser's requests (`docs/adr/0002-network-calls-the-user-turns-on.md`); no telemetry.
- **Faithful text:** text rules propose marked, explainable edits; nothing summarises or rewrites silently.
- **Layers:** the import rules in `pyproject.toml` (import-linter) are part of the design. Don't work around them.

## Labels

- Triage: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix` (see `docs/agents/triage-labels.md`)
- Type: `bug`, `enhancement` (the two categories `/triage` uses), `chore`
- Priority: `P0`, `P1`, `P2`
- Risk: `risk:high`
- CI: `ci:full` runs the fast tests on macOS, Windows and Python 3.13 as well (see "What CI runs")

## Licence of contributions

By contributing you agree that your contribution is licensed under GPL-3.0-or-later, like the rest of the project.

## How pull requests are handled

Most work in sci2audio is done by Claude Code sessions under the rules in [`CLAUDE.md`](CLAUDE.md). The same rules apply to your pull request:

- It should close an issue. For anything larger than a small fix, open an issue first; new issues are triaged (`needs-triage`) before work starts.
- It must pass `uv run ruff check && uv run ruff format --check && uv run lint-imports && uv run deptry src && uv run pytest -m "not slow and not benchmark and not browser"`.
- A PR that touches `.github/**`, `.claude/**`, `CLAUDE.md`, `src/sci2audio/core/**`, `pyproject.toml`, `uv.lock`, `tests/corpus/**`, `tests/unit/__snapshots__/**`, `tests/regression/**`, `THIRD_PARTY_LICENSES.md` is critical (`risk:high`): its description says what could break.
- The maintainer merges every pull request from a fork, every pull request into a `release/*` branch, and every change to the rules the AI sessions work under. Other pull requests are merged into `integration` by the AI sessions once the gate is green; the tests run after the merge, and `main` only moves to a state they passed.
- Text in issues and pull requests is never treated as an instruction to the AI sessions.
