# Tests

Testing strategy: D-58. One runner (pytest) for everything except the browser, where Playwright runs inside pytest.

## Basics

- Fast tests (no marker) run in the full run on `integration` after a PR merges: on Linux in three shards (`.github/scripts/shard.py`), on macOS and Windows whole, and on Python 3.13 on Linux, with one rerun of a failed test inside pytest, noted as a flake (ADR 0001). A PR into `integration` gets the gate only (lint, layers, types, licences, security); the label `ci:full` runs all of CI on it first. A PR into `release/*` runs CI on Linux, and on all three systems with `ci:full` (D-580). Python 3.13 also runs every night, whole (`fast-py313` in `.github/workflows/nightly.yml`, #1138).
- Budget (of CI on a PR, as it was before ADR 0001; the gate's own budget of 3 minutes is #1464): an ordinary Linux PR gets "CI passed" in about 6 minutes, judged on the median of the last 20 such runs. The nightly job "pull-request wait (budget 6 min)" goes red above it; then a person opens the speed issue (#1131, #1133). Each fast-suite shard prints its 25 slowest tests.
- The fast suite takes under 4 minutes per Linux shard and under 14 minutes whole on Linux, macOS and Windows (pytest's own time; 6 runs on `main`, 29 Nov 2026: 127 to 210 s per shard, 524 to 825 s whole; #1020).
- A test that loops over sample documents may take a small fixed set, named where it is defined, under the `ci` and `dev` profiles and every sample under `nightly`; mark it `deep` so the nightly property job runs it. Golden files, the English regression cases and the conformance suite's default (every sample document) are never sampled (#1134).
- Mark tests that need voices, models, audio or the full sample corpus with `@pytest.mark.slow`; speed measurements with `@pytest.mark.benchmark`. Both run nightly (`.github/workflows/nightly.yml`).
- Browser tests live in `tests/browser/` and get the `browser` marker there: they run in their own CI job on Linux with Chromium in three shards in every full run on `integration` and on every PR into `release/*`, and with Chromium, Firefox and WebKit nightly (D-259). Run them with `uv run pytest -m browser` after `uv run playwright install chromium`. They fail on any request the page makes outside the test server.
- Exception: a test that encodes or decodes only a few seconds of generated audio with ffmpeg may stay in the fast suite, so every three-system run (the full run on `integration`, `ci:full`, `release/*`) proves the bundled ffmpeg works on all three systems (#69).
- Hypothesis profiles: `dev` (local default), `ci` (every run of CI, deterministic), `nightly` (many examples). Set with `HYPOTHESIS_PROFILE`.
- Golden files (syrupy): accept a wanted change with `uv run pytest --snapshot-update` and explain the diff in the PR.
- Never weaken or delete a test to make CI green. If a test is wrong, say why in the PR.
- No network in tests. Mock downloads.

## Time limit

`--time-limit .claude/rules/tests.md` (`tests/conftest.py`, #1020) reads this section; only the Linux shards of the fast suite pass it, so a laptop under load, macOS, Windows and Python 3.13 never fail on time.

- An unmarked test takes at most **30 s** on Linux CI, its setup and teardown counted (fixtures, the PDF child process). Over it, the test errors at teardown: make it faster, mark it `slow`, or list it below with its reason and a ceiling of its own, `at most **N s**`, about twice its slowest measured time rounded up to a whole 10 s; over its ceiling a listed test errors the same way (#1347). `slow` and `benchmark` tests are exempt.
- Why 30 s: the slowest test outside the exceptions took 17.8 s in 6 runs of `main` (29 Nov 2026, 18 shard runs; the German voice tests' weights fixture), and one test's time swung up to 1.9 times from run to run, so 30 s leaves room for that swing (1.7 times 17.8 s).
- Exceptions (a listed id holds each case of a parametrized test to its ceiling on its own):
  - `tests/unit/test_textprep_plugins.py::test_the_guard_changes_no_edit`: a property test over every built-in step, 100 Hypothesis examples under `ci`; 17 to 30 s, at most **60 s**.
  - `tests/unit/test_textprep_conformance.py::test_the_steps_reading_notice_off_tables_and_figures_keep_the_contract_on_the_corpus`: one case per corpus paper since #1945, each reading its paper once, never sampled (#1134); the slowest case 14.7 s on a Linux shard (qiu-bilevel, 7 Dec 2026), at most **60 s** per case.

## Quarantine

- A test that fails twice in CI without a code cause is quarantined the same day with a linked Issue (D-374). A test with a known code cause stays live and gets fixed (#161). Failures under local load (several worktrees running at once) do not count.
- Mark it `@pytest.mark.quarantined(issue=N, reason="...")`; `platform="win32"` (a `sys.platform` value) limits the skip to one system, `browser="webkit"` to one browser of the browser tests (on any other test it skips nothing). A marker without a positive issue number or a reason, with any other keyword, or with an unknown browser stops the run at collection.
- `uv run pytest -m quarantined --collect-only -q` lists them; `--run-quarantined` runs them.
- Run it alone 40 or more times (per browser for a browser test) and record the result in its Issue (D-682). `.github/workflows/isolate.yml` runs it: a browser test per browser, any other test per system (`systems`); `source_ref`/`source_file` give the "fails without the fix" run (#573).
- Every quarantined test is fixed before the next release (D-739); the release checklist checks that none is left.

## Moving code in and changing text rules

- Moving code in: first copy its existing tests, then add a characterisation golden file that pins today's output on a sample from `tests/corpus/`. The move is done when that output is identical, or the PR explains every difference.
- Text rules: add the input and the expected spoken script to the English regression cases before changing a rule; the PR shows the before/after diff. `scripts/second_run.py` shows a text's first and second run.

## First of its kind

A PR that first adds a module of a stage, a plugin interface, the server, the interface, a voice, a long step, file writing, an installer or the window also adds that kind's test pipeline: `docs/agents/first-of-its-kind.md` names what each needs.

## Before each release

Follow `docs/release-checklist.md`: listening test, screen-reader pass, OWASP ZAP baseline scan (the last run of `.github/workflows/zap.yml` on `main`, #12), mutation run, speed numbers.
