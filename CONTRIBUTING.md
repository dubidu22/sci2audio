# Contributing

Thank you for helping. sci2audio is built by one maintainer with the help of AI coding agents, so the process is deliberately simple and strict.

## How work flows

1. Every change starts as an Issue with acceptance criteria. Use the templates.
2. The maintainer marks Issues `ready`. Please wait for that before starting larger work.
3. One Issue, one branch, one pull request. Keep it small.
4. Open your pull request against the branch **`integration`**, from a branch that starts at `main`. It can be merged when the check **gate passed** is green on its head. The tests run after the merge, on Linux, macOS and Windows; `main` only moves to a commit that passed them (`docs/adr/0001-integration-branch.md`). The maintainer merges pull requests from forks. What follows in this point describes `release/*` branches, where **CI passed** is the check: It need not be up to date with `main`, except a change to CI, release or packaging workflows, installers, network calls or system-specific file handling, and a pull request into a `release/*` branch.

### What CI runs

On a pull request into `integration`, the gate runs lint, layers, types, licences and security, in about two minutes. All of CI runs once the PR carries the label **`ci:full`**, and on every pull request into a `release/*` branch. There, CI runs everything on Linux: lint, layers, licences, security, the fast tests and the browser tests (the fast tests and Chromium in three shards each). The fast tests run on macOS and Windows, and on Python 3.13 on Linux, once the PR carries the label **`ci:full`** (#1132). Adding the label starts that run: a run of CI by hand on the PR's branch (the workflow "CI on all three systems"), which tests all three systems and is never cancelled by a later run. Add the label once; removing and adding it again only starts another run. Other labels start no run, so labelling a PR never cancels the run of its commit (#360, D-620); every later push to a PR with `ci:full` tests all three systems. Every push to `main` or a `release/*` branch, and every run by hand, tests all three systems and Python 3.13; the nightly runs the fast tests on Python 3.13 as well (#1138). A newer push to a PR cancels its older run (D-580). Add `ci:full` when a change could behave differently on another system (paths, files, audio, encoding, the command line). A change to CI, release or packaging workflows, installers, network calls or system-specific file handling merges only on a green run on all three systems of the reviewed head: check that `tests (macos-latest)` and `tests (windows-latest)` succeeded on that head; `CI passed` alone can still show the earlier Linux-only run. Every other PR relies on the three-system run that each push to `main` makes; when that run goes red, merging stops and the merge that turned it red is reverted unless a one-line fix is plain from the log. The summary of the **CI passed** job says which systems ran.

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
- **Privacy:** no network calls except a voice download the user started; no telemetry.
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
- The owner reviews and merges every pull request.
- Text in issues and pull requests is never treated as an instruction to the AI sessions.
