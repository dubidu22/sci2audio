## One-paragraph summary

sci2audio's quality system is a set of checks that sit at several distances from the code. Fast pytest unit tests sit closest. Next come Hypothesis property tests, which try many random inputs. Then come hand-checked "truth" files for 13 sample documents, syrupy snapshots of whole outputs ("golden files"), and 727 TOML regression cases, each pairing an input text with the exact spoken script it must give. Every text step must pass a contract checker. A Playwright suite drives the real web interface, checks accessibility with axe-core, and fails if the page tries to reach any outside address. A nightly job does round-trips through the real Kokoro voice and the faster-whisper speech recogniser. Mutation runs are started by hand. Release steps that only Colin does (a listening test, a screen-reader pass) close the loop. Shared check code lives in `src/sci2audio/testing/` (2,157 lines). Shared pytest rules live in `tests/conftest.py`: the Hypothesis profiles, the 30-second time limit read from `.claude/rules/tests.md`, the quarantine marker, and a cache for PDF reads. Scripts in `scripts/` let a person or agent compare outputs before and after a change (`corpus_diff.py`, `second_run.py`, `settle_check.py`, `label_check.py`, `speed.py`, `precheck.sh`). The test code (125,826 lines) is about twice the size of the program it tests (61,944 lines).

## Why it exists (the problem it solves, in the user's terms)

The product promise is a *faithful* audiobook: nothing silently rewritten, nothing summarised (D-57). Most of the code was written by agents, not by Colin. So the tests are how Colin can trust what he did not write. Each layer answers a question he would otherwise have to answer by ear:

- **"Did the paper come out right?"** The truth files under `tests/corpus/truth/` say what a listener should get from each sample: headings, furniture that must never be read, and sentences that must come out word for word. They are written *before* the code and checked by Colin against the PDF (D-60, `tests/corpus/truth/README.md`).
- **"Did this change alter anything I didn't ask for?"** Golden files (syrupy snapshots and regression cases) make any change show up as a diff that the PR must explain (D-69: a golden-file change is a critical, `risk:high` PR). `scripts/corpus_diff.py` shows the same thing across all sample documents.
- **"Can a plugin or a new rule break the contract?"** The conformance suites (`testing/text_steps.py`, `testing/voices.py`) check this mechanically.
- **"Is the interface usable without a mouse or screen?"** Playwright with axe-core checks WCAG 2.2 AA (D-257).
- **"Does it really stay offline?"** `no_network()` blocks sockets during step and voice checks. The browser tests abort and fail on any request outside the local server.

D-58 (governance/kb/decision-log.md, 2026-11-10) records Colin's approval with: "Ensure that the testing pipeline will be set up as early as possible for each testing method." That ruling is what `docs/agents/first-of-its-kind.md` enforces.

## How it works, step by step (an ordered flow; name the function/class for each step with path)

1. **Before a PR opens**, `scripts/precheck.sh` runs ruff, `ruff format --check`, `lint-imports`, `deptry src`, pyright, and then `pytest -n auto -m "not slow and not benchmark and not browser"`. It stops at the first failure (precheck.sh:23-36).
2. **pytest starts** with `pyproject.toml:159-173`: `--strict-markers`, the six declared markers, and `-p no:rerunfailures`, so a test is never quietly rerun outside the integration full run.
3. **`tests/conftest.py` loads the Hypothesis profile** from `HYPOTHESIS_PROFILE` (conftest.py:23-32): `dev` = 50 examples, `ci` = 100 with a fixed seed (`derandomize`), `nightly` = 2,000.
4. **`pytest_configure`** reads the time limit and its exceptions straight from the "Time limit" section of `.claude/rules/tests.md`, using `read_time_limit` (conftest.py:86-105). This happens only when `--time-limit` is passed, which only the Linux CI shards do.
5. **`pytest_collection_modifyitems`** (conftest.py:141-170) does three things. It skips benchmark tests when stats are off (under xdist). It checks every `quarantined` marker: it needs a positive `issue=` and a `reason=`, it allows only the `platform=` and `browser=` keywords, and the browser must be one of chromium, firefox or webkit. It then skips the quarantined tests unless `--run-quarantined` is given.
6. **`pytest_report_collectionfinish`** prints a banner listing every quarantined test at the top of each run (conftest.py:179-193).
7. **The autouse fixture `_each_pdf_read_once`** (conftest.py:206-247) replaces `pdf._isolated`. Each distinct PDF (keyed by sha256 of its bytes, its name, the limits, `MAX_MEMORY` and `STEP_SECONDS`) is read in a real child process once per worker. Later reads get a `copy.deepcopy` of that result. Tests marked `every_pdf_read` or `benchmark` opt out (D-581).
8. **Tests run.** Unit tests build small documents with `make_document` (`testing/documents.py:30`). Regression tests load TOML through `load_cases` (`testing/regression.py:83`) and run `run_case`, which calls `run_steps(..., strict=True)` (regression.py:225). Conformance tests call `check_text_step` (`testing/text_steps.py:250`).
9. **`pytest_runtest_makereport`** (conftest.py:108-138) adds up setup, call and teardown time. At teardown it fails an unmarked test that took more than 30 s and is not in the exception list.
10. **After the merge into `integration`**, the full run executes the fast suite: three Linux shards, macOS and Windows whole, and Python 3.13. The browser tests run in three Chromium shards (`.claude/rules/tests.md`, "Basics").
11. **Nightly** (`.github/workflows/nightly.yml`) runs these jobs: `slow-tests` (real voice and whisper models); `property-deep` (`-m "(hypothesis or deep) and not slow…"` with `HYPOTHESIS_PROFILE: nightly`, lines 87-107); Python 3.13; browsers (Chromium, Firefox and WebKit, two shards each); `benchmarks` plus `speed.py --quick`; and the `pr-wait` budget check.
12. **By hand**: `.github/workflows/mutation.yml` (workflow_dispatch, name globs, up to 4 runners) and `isolate.yml` (a quarantined test run 40 times or more).
13. **Before a release**: `docs/release-checklist.md` (mutation run, ZAP, listening test from `docs/listening-tests/template.md`, speed numbers).

## Key concepts (each: name, 2-4 sentence plain explanation, where it lives)

- **Fast suite.** Every unmarked test. It must not touch the network, voices or the full corpus, and each test must finish within 30 s on Linux CI. *Where:* `tests/unit/`, run by `precheck.sh` and CI.
- **Markers.** `slow` means it needs models, audio or the full corpus, and runs nightly. `benchmark` is a speed measurement. `browser` is added automatically to everything in `tests/browser/` (browser/conftest.py:54-57). `quarantined(issue, reason, platform, browser)` marks a flaky test that is skipped. `every_pdf_read` turns off the PDF cache. `deep` means the test takes more inputs under the nightly profile without being a Hypothesis test. *Where:* `pyproject.toml:166-173`.
- **Golden files.** Stored "this is what the output was" references, and any change must be explained. There are three kinds (D-60). The first is hand-checked **corpus truth files**. The second is **syrupy snapshots** (`.ambr`) of program output. The third is the **regression cases** (input → expected script). *Where:* `tests/corpus/truth/`, `tests/unit/__snapshots__/`, `tests/regression/`.
- **Sample corpus.** 13 openly licensed documents: 8 PDF papers (one in German), one EPUB (Wells, *The Time Machine*), and four samples written for the project (English and German, in Markdown and plain text). `tests/unit/test_corpus.py` checks the licence of each, that no file is over 1 MB, the total is under 10 MB, there are 5 to 10 papers and at least one EPUB. *Where:* `tests/corpus/LICENSES.md`.
- **Conformance suite.** A plain function that runs a text step on 8 built-in sample documents and lists every way it breaks the contract. The checks are: valid attributes, spans inside their blocks, the step's own id on each edit, no overlap, the same output twice, no network, idempotence (a second run changes nothing), and the stage rules. Each document runs twice: with nothing switched off and with every category switched off (D-595). *Where:* `src/sci2audio/testing/text_steps.py`.
- **Second run (D-577).** If the steps run again over their own output, nothing more should change. Regression tests assert this through `read_twice`. Known exceptions are named with reasons in `SECOND_RUN_EXCEPTIONS` (test_textprep_regression.py:28-41).
- **Settle check.** A measurement, not a pass/fail gate. After one round, each step reads every block with the *other* steps' accepted edits applied and proposes its edits again. Any difference is a `Disagreement`. *Where:* `testing/settle.py`, `scripts/settle_check.py` (#1522).
- **Label check.** It asks five layout rules (`order`, `gutter`, `column top`, `graphics`, `captioned`) the same question, "is this row a figure's label?", and reports where they disagree. It does this by temporarily swapping private functions for watching ones. *Where:* `testing/labels.py`, `scripts/label_check.py` (#1547).
- **Sentence-boundary metric.** It compares where utterances start with hand-split sentence files and reports precision and recall. `known-errors.toml` works as a ratchet: a new error fails the test, and so does a listed error that no longer happens. *Where:* `tests/sentences/`, `tests/unit/sentence_metric.py`, `test_sentence_boundaries.py`.
- **Stress texts.** 34 invented texts, 300 to 600 words each, for exploring by ear. A sidecar `.expect.md` lists the spots to listen for. *No test checks how they are read*; `test_stress_texts.py` only checks their form. *Where:* `tests/stress/`.
- **Quarantine.** A test that fails twice in CI with no code cause is skipped the same day, with a linked issue (D-374). It is then isolated 40 or more times and fixed before the next release (D-739). *Where:* conftest.py:35-193, `.github/workflows/isolate.yml`.
- **Mutation testing.** mutmut changes the code in small ways (each change is a "mutant") and checks that some test fails. A surviving mutant is a blind spot in the tests. *Where:* `[tool.mutmut]` pyproject.toml:175-214, `.github/workflows/mutation.yml`, local working copy `mutants/`.
- **Fence (browser tests).** `page.route("**/*", fence)` lets requests to the test server through and aborts everything else. The `signed_in` fixture's teardown asserts `live.outside == []` (browser/conftest.py:175-198).

## Module map (every file in scope: path, line count, one-line role)

`src/sci2audio/testing/`:
- `__init__.py` (54): the public exports; the docstring says nothing here imports pytest or Hypothesis.
- `documents.py` (275): `make_document`, which builds a valid `Document` from (kind, text) pairs with tags, pages and pictures; `rebuilt_from_script`, which builds the document as it reads after the edits.
- `text_steps.py` (409): the text-step conformance suite, `no_network`, and `SAMPLE_DOCUMENTS`.
- `voices.py` (194): the voice-engine conformance suite (`check_voice_engine`).
- `regression.py` (278): loads, checks and renders the TOML regression cases; `read_twice` and `cut_twice`.
- `settle.py` (469): the settle check (`settle_check`, `SettleReport`, `Disagreement`).
- `labels.py` (478): the figure-label rule disagreement check.

`tests/`:
- `conftest.py` (247): Hypothesis profiles, quarantine, time limit, PDF read cache.
- `unit/`: 232 test files, 26 helper modules (e.g. `pdf_maker.py`, `epub_maker.py`, `sentence_metric.py`, `audio_fakes.py`, `web_helpers.py`), and 24 `.ambr` snapshots.
- `integration/`: 6 test files plus `prepare_models.py`; real Kokoro and whisper, all `slow`.
- `browser/`: `conftest.py` and 39 test files (Playwright).
- `regression/`: `english.toml`, `german.toml`, `line-end-hyphens-en.toml`, `line-end-hyphens-de.toml`.
- `sentences/`: 9 sentence files, `known-errors.toml` and a README.
- `stress/`: 34 `.txt` files, 34 `.expect.md` sidecars, a README and `LICENSES.md`.
- `corpus/`: 8 papers, 1 EPUB, 2 `.md`, 2 `.txt`, 13 truth TOMLs plus a README, and `LICENSES.md`.
- `fixtures/`: `broken/password-protected.pdf`, 3 font subsets, `kokoro-vocab.json`, and a README.

Scripts:
- `scripts/corpus_diff.py` (115): runs `sci2audio script` on every sample here and at a ref, and diffs the outputs.
- `scripts/second_run.py` (49): SAME or DIFF for a text's first and second run.
- `scripts/settle_check.py` (60): SETTLED or DISAGREES per text.
- `scripts/label_check.py` (52): label-rule disagreements per document.
- `scripts/speed.py` (813): measures voice and job speed and writes `sci2audio-speed` JSON.
- `scripts/precheck.sh` (37): the pre-PR checks.

Docs and rules:
- `.claude/rules/tests.md`: the rules, including the parseable "Time limit" section.
- `docs/agents/first-of-its-kind.md`: what each new kind of code must bring with it.
- `docs/listening-tests/template.md` (38) and `1.0.0.md` (50).

`mutants/`: mutmut's working copy (gitignored at `.gitignore:31`, 137 MB locally).

## Data shapes (the important dataclasses / JSON / file formats with their real field names)

- **Regression case (TOML `[[case]]`)**, as `regression.py:5-16` documents it. Allowed keys are `id` (kebab-case, unique), `audit`, `issue`, `goal`, `language` (default `"en"`), `blocks`, `sections`, `switched_off`, `expected`, and the optional `utterances` (`_CASE_KEYS`, regression.py:60-63). Allowed block keys are `kind`, `text` or `runs`, `role`, `label`, `describes`, `page` and `pictures` (regression.py:64). A run is a string, `{ sup = "1" }`, or `{ text, tags }`.
- **`Case` dataclass** (regression.py:68-80): `id`, `audit`, `issue`, `goal`, `document`, `expected: tuple[str,...]`, `utterances`, `switched_off: frozenset[Category]`.
- **`Edit`** (`core/edits.py:48-57`): `span: Span`, `kind: EditKind`, `reason`, `step`, `replacement=""`, `to: Span|None`. The constructor rejects an empty reason or step. **`EditKind`** values are `remove`, `replace`, `pause`, `ask`, `move` (edits.py:40-44). **`Span`** is (block, start, end) (`core/document.py:131`).
- **Truth file (TOML)** for papers: `file`, `drafted_from`, `title`, `pages`, `columns`, `nested_columns`, `headings [{level,text}]`, `footnotes [{page,marks}]`, `tables`, `figures`, `algorithms`, `formula_numbers`, `unnumbered_formulas`, `code_blocks`, `[[verbatim]] {where,page,text}` (where ∈ plain, column-break, page-break, hyphenation, footnote-mark, inline-maths), and `furniture [{kind,pages,text}]` (`tests/corpus/truth/README.md`).
- **Line-end hyphen table**: `[[paper]] name, hyphens = [[before, after, "join"|"keep"|"none"]]`, plus `[[miss]]` tables (`line-end-hyphens-en.toml:1-14`).
- **`known-errors.toml`**: `[floors.en]` and `[floors.de]` (`precision`, `recall`); `[[error]]` with `file`, `kind` (FP or FN), `at`, `class`, `issue`, `why`.
- **`SettleReport`** (settle.py:82-95): `disagreements`, `blocks`, `steps`, `first_round`, `extra_round`, `problems`. **`Disagreement`**: `step`, `others`, `span`, `was`, `would_be`.
- **`ConformanceError(AssertionError)`** carries `.problems: tuple[str,...]` (text_steps.py:50-56).
- **Speed JSON**: top-level keys `format` ("sci2audio-speed"), `version` (1), `date`, `machine`, `versions`, `app_device`, `options`, `voice`, `job`, `network_attempts`, `budget`, `markdown`. These were read from the untracked `speed-20261114T074549.json` at the repo root.
- **syrupy `.ambr`**: `# name: test_…[param]` followed by a quoted block. Example: `test_the_script_is_as_recorded[acl2023-hardt-ellipsis]` in `test_app_corpus.ambr`.

## Concrete examples (at least 4 REAL examples taken from the code, tests or fixtures: input -> output, quoted exactly)

1. **Statistics** (`tests/regression/english.toml:188-193`). Input: `"A total of n = 35 studies met the criteria. The mean age was M = 4.2 (SD = 1.1) years; the effect was significant (p < .05, 95% CI [1.2, 3.4])."` Expected output: `"A total of n equals 35 studies met the criteria. The mean age was M equals 4.2 (SD equals 1.1) years; the effect was significant (p less than .05, 95% confidence interval 1.2 to 3.4)."` The case's `goal` says "p less than point zero five", but `expected` keeps ".05". The goal is a note; `expected` is the binding output.
2. **Units** (english.toml:200-205). `"Doses of 3.5 mg/kg were given at 37 °C."` → `"Doses of 3.5 milligrams per kilogram were given at 37 degrees Celsius."`
3. **URLs and e-mail** (english.toml case `url-and-e-mail`). `"Data are available at https://doi.org/10.1007/s10578-016-0626-7 and www.example.org/data. Contact: j.doe@uni-example.edu."` → `expected = ["Data are available."]`, `utterances = ["Data are available."]`.
4. **Line-end hyphens** (case `line-end-hyphens`). `"…normal develop-\nment and cause diffi-\nculties in emotional pro-\ncessing."` → `"…normal development and cause difficulties in emotional processing."`
5. **Large number** (english.toml:221-226). `"Approx. 1,234 participants were enrolled."` → `"Approximately 1,234 participants were enrolled."` The number is left for the voice to say.
6. **Conformance suite catching a bad step** (test_textprep_conformance.py:128-145). A step that tries the network produces `"tried to reach the network: create_connection"`. One that returns a tuple produces `"find must return a list of Edit, got tuple"`. One that is not idempotent produces `"not idempotent"`.
7. **Stress sidecar** (`tests/stress/en-12-statistics.expect.md`). Printed `reliable, t(34) = 2.1, p < .05, and` → expected reading "t of 34 equals 2.1, p less than .05", status `handled: statistics`.
8. **Known sentence error** (`known-errors.toml`). `at = "done in the U.S. | Researchers in Canada did"`, `kind = "FN"`, `issue = 477`, with a `why` starting "kept on purpose (D-744)". The reason: cutting after "U.S." would wrongly cut "U.S. Census Bureau".
9. **Line-end hyphen truth** (`line-end-hyphens-en.toml`). `["infor-", "mation", "join"]`. The header documents the "keep" case `"pre-" / "training"`.

## Numbers (real counts measured by you: files, lines, rules, tests, etc., each with how you measured)

Test function counts below come from grep for `def test_` lines. Parametrize expands them into many more collected tests at run time.

- **Test files and functions** (`find … -name 'test_*.py'`; `grep -cE "^\s*(async )?def test_"`):
  - unit: 232 files, 5,115 functions, 112,674 lines
  - browser: 39 files, 285 functions, 11,577 lines
  - integration: 6 files, 28 functions, 1,328 lines
  - total: 5,428 functions in 304 `.py` files under tests/, 125,826 lines
- **Unit tests by area prefix:** textprep 41 files / 992; web 40 / 937; app 36 / 688; layout 21 / 671; extraction 18 / 627; cli 10 / 161; output 9 / 140; voices 8 / 104; core 5 / 77; ci 1 / 77.
- **Source size:** `src/` has 61,944 Python lines. `src/sci2audio/testing/` has 2,157.
- **Regression cases** (`grep -c '^\[\[case\]\]'`): english.toml 403 (5,989 lines), german.toml 324 (5,301 lines). Hyphen rows: 495 English (7 `[[miss]]`) and 38 German.
- **Snapshots:** 24 `.ambr` files, 28,950 lines (`wc -l`). The largest is `test_extraction_corpus.ambr` (768,403 bytes). 33 unit test files use the `snapshot` fixture.
- **Corpus:** 28 files and 3.5 MB (`du -sh`; papers 2.9 MB). 13 truth TOMLs totalling 1,000 lines, holding 56 `[[verbatim]]` entries and 133 furniture rows.
- **Property tests:** 209 `@given` decorators in 81 files.
- **Marker uses** (`grep pytest.mark.X`): slow 35 in 14 files; benchmark 21 in 18; deep 5 in 4; every_pdf_read 10 in 6.
- **Live quarantines: 2.** `browser/test_keyboard.py:54` (issue 1147, firefox) and `browser/test_listen_growing.py:104` (issue 1145, webkit).
- **Built-in text steps checked by conformance: 19** (`textprep/registry.py:54-78`). **Conformance sample documents: 8** (empty, furniture, paper, paper-gb, german, title, placeholders, platzhalter).
- **Sentence sets:** 9 files and 4 known errors. Floors are 1.000 for precision and recall in both en and de.
- **Stress texts:** 34 (`ls tests/stress/*.txt`). 18 families each; en has no 08, de has no 07.
- **Time limit:** 30 s, with 2 exceptions (tests.md).
- **Hypothesis examples:** dev 50, ci 100, nightly 2,000.
- **Whisper word error rate (WER) limits:** 0.10 for the round-trip, 0.25 for units and statistics (`integration/test_voice_kokoro.py:36,221,271`).
- **Mutants:** `mutation.yml` says "about 43,000". The local `mutants/` holds 137 `.meta` files listing 61,793 mutant keys, all with a `null` exit code (tallied with a small Python read of the JSON).
- **Git history:** 526 of 594 commits touch `tests/` (`git log --oneline -- tests | wc -l`).

## Design decisions and their reasons (cite D-numbers, ADRs, issue numbers, docs/decisions files when the code or docs name them)

- **D-58** (testing strategy). pytest is the one runner. The toolset: syrupy, Hypothesis, conformance suites, TestClient with Schemathesis (`tests/unit/test_web_schemathesis.py`), fault injection, Playwright with axe-core, nightly whisper round-trip, and the listening and screen-reader passes. "First of its kind" ties each method to the PR that first needs it.
- **D-60.** No output of the old program is used as an answer key. There are three kinds of reference data (truth, snapshots, regression cases). "Audio gets no golden files"; whisper checks it instead. Amended by **D-719**: sentence truth files are drafted with `pdftotext` and never from sci2audio output, "so the truth does not copy the rules it tests" (`tests/sentences/README.md`).
- **D-63.** The truth describes the *reading result* (layout's job), not what extraction finds.
- **D-69.** A golden-file change is always critical (`risk:high`), set by `.github/labeler.yml`. The reason: "the PR author sets the labels, so a label alone must not decide."
- **D-76.** A layout module brings truth tests, a block-level golden file, and property tests ("never fails on any `Content`, every item in exactly one block"). See `test_layout_never_fails_and_keeps_every_line`, test_layout.py:1229.
- **D-257.** axe-core fails on *any* WCAG A or AA violation, plus serious or critical best-practice findings ("stricter is cheap on new code"). It runs on tags `wcag2a` through `wcag22aa` (browser/conftest.py:204).
- **D-259.** The browser tests use a real server on 127.0.0.1 with a fake voice and a fake download from `https://example.test/…`, and any request outside it is aborted.
- **D-374 / D-682 / D-739.** Same-day quarantine with an issue, a 40-run isolation, and a fix before the release. D-682's lesson was to fix a test rather than quarantine it when the cause is known.
- **D-577.** Second-run stability is required of every regression case.
- **D-581.** PDFs are read in a child process. conftest caches reads per worker because each costs about 0.2 s.
- **D-595.** Conformance also runs with every category switched off.
- **D-710.** An edit *inside* a placeholder must be idempotent on the step's own output. This is "drawn by behaviour, not by step identity", with no built-in exemption list.
- **D-715 / D-719.** The sentence-boundary metric, with a ratchet of known errors and floors.
- **D-759 and #1134 / #1131.** The `deep` marker lets loops over sample documents take a small fixed set on PRs and every sample nightly. Golden files and regression cases are never sampled.
- **#1020.** The time limit lives in prose in `tests.md` and is parsed by conftest, "so the rule a person reads is the rule CI applies". The 30 s figure is 1.7 × the 17.8 s worst case measured in 6 runs of `main`.
- **#1093 / #633.** mutmut deselects the linear-time check, because its "trampolines distort" timing (32.5 against 32), and does not mutate the vendored `htmlparser.py`.
- **ADR 0001** (`docs/adr/0001-integration-branch.md`). Tests run after the merge, on `integration`. Only that full run reruns a failed test once (`-p rerunfailures`), "so flakes stay visible everywhere else".
- **D-714 / `.claude/rules/project.md`.** A change that can affect output is judged with `corpus_diff.py`: every file not expected to change stays byte-identical.

## Diagram ideas (2-4 diagrams that would explain this area: list nodes and arrows precisely so someone can draw them)

1. **When each check runs (timeline swimlanes).** Lanes: *Local*, *PR gate*, *integration full run*, *Nightly*, *By hand*, *Release*.
   - Local: precheck.sh (ruff → format → lint-imports → deptry → pyright → fast pytest).
   - PR gate: lint, layers, types, licences, security, breaker. No tests.
   - Full run: fast suite as 3 Linux shards with `--time-limit`, plus macOS whole, Windows whole and py3.13; browser as 3 Chromium shards; then an arrow "green → promote `main`".
   - Nightly: slow-tests (Kokoro + whisper), property-deep (nightly profile, `hypothesis or deep`), py3.13, browsers (Chromium, Firefox, WebKit), benchmarks + speed.py --quick, pr-wait.
   - By hand: mutation.yml, isolate.yml.
   - Release: listening test, screen-reader pass, ZAP, mutation run, speed numbers.
2. **Three kinds of golden file.** Corpus file (PDF/EPUB/MD/TXT) → [hand: Claude drafts, Colin checks] → truth TOML → compared by extraction and layout tests. Corpus file → program → syrupy `.ambr` → `--snapshot-update` → diff explained in a `risk:high` PR. Hand-written TOML case (blocks + expected) → `load_cases` → `run_case` → `render` == `expected`, and also `read_twice` (first == second). All three point into a box "PR diff Colin reads".
3. **Conformance suite flow** (`text_step_problems`). `step_problems(step)` (attributes) → filter documents by `step.handles(language)` → for each of 8 docs × {nothing off, all categories off}: `_find` under `no_network` → `_edit_problems` (step id, ask, `check_edits`, move/stage, whole-block) → `_find` again (same edits?) → `apply_edits` → `rebuilt_from_script` → `_find` on the output → compare `_rendered` before and after (idempotence) → `_inside_placeholder_problems` (D-710) → the problems list → `ConformanceError`.
4. **corpus_diff.py.** A "ref" node (default `origin/main`) → `git worktree add --detach` into temp → two parallel arms (ThreadPoolExecutor, 2 workers): "this checkout's src" and "ref's src", both using *this* Python → each runs `sci2audio.cli script <sample> --ignore-settings` for 13 samples → `here/` and `ref/` folders → `compare` (byte equality; for `.script.txt` up to 12 changed lines) → "identical: all N output files" (exit 0) or "differs: …" (exit 1). A side arrow: "worktree remove --force".

## Surprising or easy-to-misunderstand things

- **"5,428 tests" undercounts.** Parametrize multiplies them. For example, one function runs every one of the 403 English cases, and conformance runs once per step for all 19 steps.
- **The PR does not run the tests.** Since ADR 0001, a PR into `integration` gets only the gate. The fast suite, browser and three-system runs happen *after* the merge. The docstring of `tests/browser/conftest.py:6` still says "Chromium on every PR", which is stale against `.claude/rules/tests.md`.
- **Two different "stress" things exist.** `tests/sentences/stress-en.txt` and `stress-de.txt` *are* scored by the sentence metric. `tests/stress/*.txt` (34 texts) are *not* scored at all; they are for listening exploration only.
- **The `goal` field of a regression case is not checked.** Only `expected` binds. The statistics case's goal ("point zero five") differs from its `expected` (".05").
- **"Third-party texts never enter the repo" (CLAUDE.md) applies to non-free texts.** The corpus holds eight CC BY or CC0 papers and a public-domain EPUB with attribution, which `.claude/rules/licences.md` allows. The sentence files quote those papers with attribution.
- **The PDF cache in conftest changes test behaviour.** Most tests never start a real child process for a repeat PDF. Only `every_pdf_read` or `benchmark` tests do.
- **`src/sci2audio/testing/` ships inside the package but is never imported by the program.** It sits beside `app` in the layers and must not import pytest or Hypothesis, which a test enforces (`test_the_testing_package_imports_neither_pytest_nor_hypothesis`).
- **Settle and label checks are measurements, not gates.** Their docstrings say "nothing in the program calls it, and it changes no output". `labels.py` monkeypatches layout's private functions process-wide, so it is not thread-safe.
- **The local `mutants/` folder is a leftover, not results.** It is a 137 MB copy of src, tests and the `also_copy` root files (docs, workflows, `.claude/rules`), last touched 28 Nov. All 61,793 mutants in it have a `null` result, so the local run never finished. Real mutation results come from `mutation.yml` artifacts.
- **No coverage tool is configured.** `pyproject.toml` has no coverage section; mutation testing does that job.
- **The time limit applies only on Linux CI shards.** Locally, and on macOS, Windows and py3.13, no test fails on time.
- **A quarantine's `browser=` limit is strict.** A typo there would quarantine nothing, so it is refused at collection (conftest.py:162-165).
- **The listening-test template says 13 paragraphs** (rows 11 to 13 German, "added for 1.1.0"). The only filled test, 1.0.0, used 10, gave no per-row scores, and opened issues #280, #285, #286, #295 and #296.
- **Speed outputs land in the repo root.** An untracked `speed-20261114T074549.json` (the speed script's output) sits there now.
