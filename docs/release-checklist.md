# Release checklist

Copy this list into the release Issue and tick each item.

## Automatic (must be green)

- [ ] CI on the release branch is green (`CI passed`), and the last full run on `integration` is green, so `main` holds what was merged (ADR 0001).
- [ ] Last nightly run is green: slow tests, property tests with many examples, benchmarks.
- [ ] No open Dependabot security alert.
- [ ] CI, nightly and release ran on a uv-managed Python 3.12.16 or newer (each job's log says `Using CPython 3.12.x`, never an interpreter at a runner path such as `/usr/local/bin` or `hostedtoolcache`) (D-378).
- [ ] No quarantined tests (D-374): `uv run pytest -m quarantined --collect-only -q` collects none, and the "Quarantined tests" list in the CI job summary says "none". Fix each one and close its issue first.
- [ ] **OWASP ZAP baseline scan** (#12, D-364 to D-372): the last run of the "ZAP baseline scan" workflow on `main` is green (no High or Medium alert, every Low one accepted with a reason in `scripts/zap/accepted.toml`, every route scanned in English and German). Paste its `zap-summary.md` (the run's summary page) into the release Issue. Start a run by hand (Actions → ZAP baseline scan → Run workflow) if the last one is older than the release candidate.
- [ ] The ZAP image pinned in `scripts/zap_scan.py` is less than three months old; if not, update the digest in a PR of its own and let the scan run on it (D-370).

- [ ] **Installers** (#215, #13): the last `ci:installers` run of the release candidate is green on all four runners (built on macOS, Windows and ubuntu-22.04; installed and tested on those and ubuntu-24.04: command line, an English and a German audiobook, offline, the window's self test or the browser with Quit, Playwright on the Linux app's pages, the uninstaller), and both jobs "installed package" are green: the `.deb` in an `ubuntu:22.04` container and the `.rpm` in a `fedora:39` container, installed, tested and removed with no network (#643). The release workflow runs the same workflow again from the tag before publishing; nothing is published unless it passes.
- [ ] The pins in `packaging/ffmpeg/sources.env` and `packaging/tools.env` are current: FFmpeg's latest point release of its series, Inno Setup's, appimagetool's and nFPM's latest release. A newer one goes in a PR of its own with its SHA-256.

## By hand (about an hour)

For a tester release (as 1.4.0, D-797 q5) the listening test, the screen-reader pass and the speed numbers may be skipped; the mutation run and the ZAP scan are then started by workflow dispatch and their results pasted into the release Issue.

- [ ] **First start of the downloaded installers:** download the `.dmg` and the `setup.exe` from the release page on a real Mac and PC, and go through the first-start steps of `docs/installing.md` once (CI cannot reproduce the quarantine a browser download gets). Start the app as a person does: a double-click in Finder (macOS) and the Start menu or desktop entry in Explorer (Windows), never a program by its path; 1.4.0's bundle started the command line from Finder and passed every start by path (#716). Optional for a tester release.

- [ ] **Listening test:** follow `docs/listening-tests/template.md` with the same 10 paragraphs; save the result as `docs/listening-tests/<version>.md` and compare with the last release.
- [ ] **Screen-reader pass:** one full job (open a file, read the pre-analysis, start, play, use read-along, and at 320 px scroll the library table sideways with the arrow keys) with VoiceOver on macOS and NVDA on Windows, keyboard only. Note every problem as an Issue.
- [ ] **Mutation run:** Actions → Mutation testing → Run workflow, split so that no runner reaches its limit: a job ends after 350 minutes and its run step stops itself after 300, leaving every mutant it did not reach "not checked". Name the mutants by function globs (`sci2audio.textprep.citations.xǁ_Rulesǁ_decide*`; a glob takes every function its name starts) and the tests by the files that cover them; each dispatch deals its globs out over up to four runners in turn. `textprep` is too large for one dispatch: `citations` alone (about 5,700 mutants) took three dispatches of four runners, its functions dealt so that each runner holds about 450 mutants (#1098), where `numbers_de`, `units` and `statistics` each finished on one runner in 75 minutes or less (1.5.0 run). Leave out `_Rules._mixed` mutants 7 and 55 by name (glob `xǁ_Rulesǁ_mixed__mutmut_[12345689]` and the like): they loop forever while filling a list, and the runner dies with "received a shutdown signal" and no results. The survivors are listed in each runner's job summary (up to 300 per result) and, all of them, in its `mutation-results-N` artifact (kept 14 days). Judge each survivor by whether it changes a reading: compare the mutant with the code on texts that run its mutated line (#1098 describes the comparison); add a test for each one that does, and list the rest (only a reason, only white space, or no difference found).
- [ ] **Speed:** after `uv run sci2audio voices download`, run `uv run python scripts/speed.py` on the MacBook Pro M4 (about 10 minutes: MPS and CPU); paste its rows into `docs/baseline.md`, keep its JSON file with the release notes, and compare with the performance budget there.
- [ ] **Install from PyPI** on a clean machine or fresh user account and convert one corpus file. The release workflow's `from-pypi` jobs do this on clean Linux, macOS and Windows runners after publishing (#80); a person's own machine is still worth one try.

## Release

- [ ] `CHANGELOG.md` updated, and the version's heading carries the release date: `## [X.Y.Z] - YYYY-MM-DD` (the release workflow refuses a tag whose version has no dated heading); version bumped in `src/sci2audio/__init__.py`.
- [ ] Before the tag, the release workflow run by hand on the release branch (Actions → Release → Run workflow; it publishes nothing) is green: the built wheel installed with uv (`installed wheel`) and with the README's pipx line on Python 3.12 (`installed wheel with pipx`, #1122) on Linux, macOS and Windows, each run on a corpus PDF.
- [ ] Tag `vX.Y.Z` pushed; the release workflow installs the built wheel with uv and with pipx again, builds and tests the installers, publishes to PyPI only when all of them passed and after the `pypi` environment's approval, and makes the GitHub release with the wheel, sdist, installers (on Linux the AppImage, the `.deb` and the `.rpm`), `sci2audio-X.Y.Z-sources.tar`, `SHA256SUMS.txt` and attestations.
- [ ] The release page's download table names the installers' sizes (from the release run's summary).
- [ ] Learning note for the phase written in `docs/learning/`.

## After the tag

- [ ] **R3:** what `release/X.Y` holds and `main` does not (the version, the changelog date, hotfixes) is brought back as cherry-pick PRs into `integration`, never as a forward-merge of the branch: under squash merging a forward-merge loses its merge parent, and later hotfixes would replay as conflicts (ADR 0001). `main` has them once the full run is green; then the milestone closes.
