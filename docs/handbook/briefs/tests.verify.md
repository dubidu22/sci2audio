## One-paragraph summary

sci2audio checks its quality at several distances from the code:

- **Fast pytest tests** sit closest to the code.
- **Hypothesis property tests** try many random inputs: 209 `@given` tests in 81 files.
- **Golden files** come in three kinds: hand-checked "truth" files for the 13 sample documents, syrupy snapshots of whole outputs (24 `.ambr` files), and 727 TOML regression cases. Each regression case pairs an input text with the exact spoken script it must give (403 English, 324 German).
- **A contract check (the conformance suite):** every text step must pass it, and so must every voice engine.
- **A Playwright suite** drives the real web interface, checks accessibility with axe-core, and fails if the page tries to reach any outside address.
- **A nightly job** does round-trips through the real Kokoro voice and the faster-whisper speech recogniser.
- **Mutation runs** are started by hand.
- **Release steps that only Colin does** close the loop: a listening test and a screen-reader (VoiceOver) pass.

Where the pieces live:

- **Shared check code** is in `src/sci2audio/testing/` (7 files, 2,157 lines). The program itself never imports it.
- **Shared pytest rules** are in `tests/conftest.py` (247 lines): the Hypothesis profiles, the quarantine marker, the 30-second time limit read from `.claude/rules/tests.md`, and a cache of PDF reads.
- **Scripts in `scripts/`** let a person or agent check outputs before and after a change: `corpus_diff.py`, `second_run.py`, `settle_check.py`, `label_check.py`, `speed.py` and `precheck.sh`.

The test code is about twice the size of the program it tests: 125,826 lines of Python under `tests/` against 61,944 under `src/`.

## Why it exists (the problem it solves, in the user's terms)

The product promises a *faithful* audiobook: nothing silently rewritten, nothing summarised (D-57). Agents wrote most of the code, not Colin, so the tests are how Colin can trust code he did not write. Each layer answers a question he would otherwise have to answer by ear:

- **"Did the paper come out right?"** The truth files under `tests/corpus/truth/` say what a listener should get from each sample:
  - the headings;
  - the furniture that must never be read;
  - the sentences that must come out word for word.

  Claude drafts each one from the PDF or EPUB, and Colin checks it against the file. They are written before the code that has to meet them (D-60, `tests/corpus/truth/README.md`).
- **"Did this change alter anything I didn't ask for?"** Golden files (syrupy snapshots and regression cases) make any change show up as a diff that the PR must explain. Under D-69 a golden-file change is critical, and `.github/labeler.yml` labels it `risk:high`. `scripts/corpus_diff.py` shows the same thing across all 13 sample documents.
- **"Can a plugin or a new rule break the contract?"** The conformance suites check this mechanically: `testing/text_steps.py` for text steps and `testing/voices.py` for voice engines.
- **"Is the interface usable without a mouse or without a screen?"** Playwright with axe-core checks against WCAG 2.2 AA (D-257), and keyboard-only tests walk the flow.
- **"Does it really stay offline?"** `no_network()` blocks sockets while the step checks run. The browser tests abort and fail on any request outside the local server, and their Python side also runs under `no_network`.

D-58 is in `governance/kb/decision-log.md`, dated 2026-11-10. Colin approved it with the words "Ensure that the testing pipeline will be set up as early as possible for each testing method." `docs/agents/first-of-its-kind.md` enforces this: "This keeps every testing method of D-58 in place from the moment it can exist."

## How it works, step by step (an ordered flow; name the function/class for each step with path)

1. **Before a PR opens**, `scripts/precheck.sh` runs these checks in order, stopping at the first failure (`check` helper, precheck.sh:19-27; tests at 28-37):
   1. `ruff check`
   2. `ruff format --check`
   3. `lint-imports`
   4. `deptry src`
   5. `pyright`
   6. `pytest -q -p no:cacheprovider -n auto -m "not slow and not benchmark and not browser"`
2. **pytest starts** with the settings in `pyproject.toml:159-173`:
   - `addopts = ["-ra", "--strict-markers", "-p", "no:rerunfailures"]`;
   - the six declared markers;
   - `testpaths = ["tests"]`.

   Because the rerun plugin stays unloaded, a failed test is never quietly rerun outside the full run on `integration`.
3. **`tests/conftest.py` loads the Hypothesis profile** named by `HYPOTHESIS_PROFILE` (conftest.py:23-32):
   - `dev` is the local default: 50 examples.
   - `ci` gives 100 examples with `derandomize=True` (a fixed seed), `deadline=None`, and the too_slow health check suppressed. CI sets `HYPOTHESIS_PROFILE: ci`.
   - `nightly` gives 2,000 examples with `deadline=None`.
4. **`pytest_configure`** (conftest.py:102-105) calls `read_time_limit` (conftest.py:86-99). That function reads the limit (`at most **N s**`) and the exceptions from the "## Time limit" section of `.claude/rules/tests.md`, and it refuses an exception that gives no reason. All of this happens only when `--time-limit` is passed, and only the Linux shards of the fast suite pass it (`.github/workflows/ci.yml:233`).
5. **`pytest_collection_modifyitems`** (conftest.py:141-170) does three things:
   - It skips tests that use the `benchmark` fixture when pytest-benchmark gives no stats: under xdist, or with `--benchmark-disable`.
   - It checks every `quarantined` marker. The marker needs a positive int `issue=` and a `reason=`, allows only the `issue`, `reason`, `platform` and `browser` keywords, and takes `browser` only as one of chromium, firefox or webkit.
   - It skips each quarantined test unless `--run-quarantined` is given. A `platform` or `browser` value limits the skip to that system or browser.
6. **`pytest_report_collectionfinish`** (conftest.py:179-193) prints a banner listing every quarantined test at the top of each run.
7. **The autouse fixture `_each_pdf_read_once`** (conftest.py:206-247) replaces `pdf._isolated`, the function that reads a PDF in a child process.
   - Each distinct read is done in a real child once per worker. A read is keyed by the target, the sha256 of the file's bytes, its name, the `pdf._LIMITS` values, `MAX_MEMORY` and `STEP_SECONDS`.
   - Later reads get a `copy.deepcopy` of the cached result, and the child's progress steps are replayed.
   - Reads of page regions (`extra`), unreadable paths and cancelled reads always go to the real reader.
   - Tests marked `every_pdf_read` or `benchmark` opt out (D-581).
8. **The tests run.**
   - Unit tests build small documents with `make_document` (`testing/documents.py:30`).
   - Regression tests load TOML through `load_cases` (`testing/regression.py:83`) and run `run_case` (regression.py:225), which calls `run_steps(..., strict=True)` at line 228. They then check the second run through `read_twice` (regression.py:249).
   - Conformance tests call `check_text_step` (`testing/text_steps.py:250`).
9. **`pytest_runtest_makereport`** (conftest.py:108-138) adds up setup, call and teardown time. At teardown it fails a test that went over the limit unless one of these holds:
   - the test already failed;
   - it is marked `slow` or `benchmark`;
   - its id is in the exception list.
10. **After the merge into `integration`**, the full run (`ci.yml`, started by `integration.yml`) runs the fast suite in these legs:
    - three Linux shards with `--time-limit` and `--snapshot-warn-unused`;
    - macOS whole;
    - Windows whole;
    - Python 3.13 on Linux.

    Only this run loads `-p rerunfailures --reruns 1`. The browser tests run in three Chromium shards (`.claude/rules/tests.md`, "Basics"). When the run is green, `main` is promoted.
11. **Nightly** (`.github/workflows/nightly.yml`) runs these jobs:
    - `slow-tests`: `pytest -m slow` on ubuntu, macOS and Windows, with the real voice and whisper models and `HYPOTHESIS_PROFILE: nightly`.
    - `property-deep`: `-m "(hypothesis or deep) and not slow and not benchmark and not browser"` with `HYPOTHESIS_PROFILE: nightly` (lines 87-107).
    - `fast-py313`.
    - `browsers`: Chromium, Firefox and WebKit on Linux, plus WebKit on macOS, two shards each.
    - `benchmarks`: `pytest -m benchmark`, plus `speed.py --quick --device cpu`.
    - `pr-wait`: the budget check, "pull-request wait (budget 6 min)".
12. **By hand**, two workflows can be started:
    - `.github/workflows/mutation.yml` (workflow_dispatch): it takes mutant name globs and test paths and spreads them over 1 to 4 runners.
    - `isolate.yml` (workflow_dispatch): it runs named tests 40 times by default per browser or system, over 2 runners by default (up to 4), in `stop` or `full` mode.
13. **Before a release**, Colin follows `docs/release-checklist.md`:
    - the mutation run;
    - the ZAP baseline scan;
    - the listening test, using `docs/listening-tests/template.md`;
    - the screen-reader pass;
    - the speed numbers.

## Key concepts (each: name, 2-4 sentence plain explanation, where it lives)

- **Fast suite.** Every test with none of the markers slow, benchmark or browser.
  - It must not touch the network, voices or the full corpus.
  - On the Linux CI shards each test must finish within 30 s, counting setup and teardown.
  - A few modules also set a pytest-timeout ceiling, for example `pytestmark = pytest.mark.timeout(120)` in `test_extraction_corpus.py`.

  *Where:* mostly `tests/unit/`. A few unmarked helper tests in `tests/integration/` also run in it. `precheck.sh` and CI run it.
- **Markers.** pyproject declares six:
  - `slow`: needs models, audio or the full corpus; runs nightly.
  - `benchmark`: a speed measurement with pytest-benchmark; runs nightly.
  - `browser`: added automatically to everything in `tests/browser/` (browser/conftest.py:53-56).
  - `quarantined(issue, reason, platform=None, browser=None)`: a flaky test that is skipped until its issue is fixed.
  - `every_pdf_read`: turns off the PDF cache.
  - `deep`: the test takes more inputs under the nightly profile without being a Hypothesis test (D-759).

  *Where:* `pyproject.toml:166-173`.
- **Golden files.** Stored references of what the output must be. Any change to one must be explained in a `risk:high` PR. D-60 names three kinds:
  - hand-checked **corpus truth files** (TOML);
  - **syrupy snapshots** (`.ambr`) of the program's output;
  - **regression cases** (input blocks → expected script).

  *Where:* `tests/corpus/truth/`, `tests/unit/__snapshots__/`, `tests/regression/`.
- **Sample corpus.** 13 openly licensed documents:
  - 8 PDF papers: 7 under CC BY 4.0 and one CC0 (Liu), with one paper in German (Maass, PrivacyScore);
  - 1 public-domain EPUB (Wells, *The Time Machine*);
  - 4 CC0 samples written for the project: English and German, in Markdown and plain text.

  `tests/unit/test_corpus.py` checks that every file has exactly one licence row, that each licence is on the allowed list, that no file is over 1 MB, that the total is under 10 MB, that there are 5 to 10 papers and at least one EPUB, and that an own Markdown and an own text sample exist. *Where:* `tests/corpus/LICENSES.md`.
- **Conformance suite (text steps).** A plain function, `check_text_step`, that runs a text step on the 8 `SAMPLE_DOCUMENTS` in the step's languages and lists every way the step breaks the contract. It checks:
  - valid attributes (`step_problems`);
  - spans inside their blocks with no overlap (`check_edits`);
  - the step's own id on each edit;
  - whole-block edits for a block step;
  - moves only from a move step;
  - the same edits for the same input;
  - no network;
  - idempotence (a second run on its own output changes nothing);
  - the D-710 check for edits inside a placeholder.

  Built-in steps are run with `allow_ask=False`, so they may not propose `ask` edits. Each document runs twice: with nothing switched off, and with every category switched off (D-595). *Where:* `src/sci2audio/testing/text_steps.py`.
- **Voice conformance suite.** `check_voice_engine` checks a voice engine in the same way. The slow Kokoro tests run it (`test_kokoro_passes_the_conformance_suite`). *Where:* `src/sci2audio/testing/voices.py`.
- **Second run (D-577 in the code).** When the steps run again over their own script, nothing more should change.
  - Every regression case asserts this through `read_twice` (`test_the_script_reads_the_same_on_a_second_run`).
  - Known exceptions are named with their reasons in `SECOND_RUN_EXCEPTIONS` (test_textprep_regression.py:27-38; two entries, #1082 and #1363). Each runs as a strict xfail, so when it gets fixed the test fails until the entry is removed.
- **Settle check.** A measurement, not a pass/fail gate. After one round, each step reads every block with the *other* steps' accepted edits applied and proposes its edits again. Any difference is a `Disagreement`. *Where:* `testing/settle.py` and `scripts/settle_check.py` (#1522).
- **Label check.** It asks five layout rules (`order`, `gutter`, `column top`, `graphics`, `captioned`) the same question about each row: "is this row a figure's label?". It then reports the rows where they disagree. To hear the answers, it temporarily swaps layout's private functions for watching ones (`_watching`). *Where:* `testing/labels.py` and `scripts/label_check.py` (#1547).
- **Sentence-boundary metric.** It compares where utterances start against hand-split sentence files and reports precision and recall.
  - `known-errors.toml` works as a ratchet: an unlisted error fails the test, and so does a listed error that no longer happens.
  - The precision and recall floors apply to the natural sets only, not the stress sets.

  *Where:* `tests/sentences/`, `tests/unit/sentence_metric.py`, `tests/unit/test_sentence_boundaries.py`.
- **Stress texts.** 34 made-up texts of 300 to 600 words, for exploring by ear (#1443). A sidecar `.expect.md` next to each text lists the spots to listen for, with a status for each. *No test checks how they are read.* `test_stress_texts.py` only checks their form: that each has its sidecar and licence row, its length, and that every listed spot is still in its text. *Where:* `tests/stress/`.
- **Quarantine.** A test that fails twice in CI with no code cause is skipped the same day, with a linked issue (D-374). It is then isolated with 40 or more runs (D-682, D-739) and fixed before the next release (D-739). *Where:* conftest.py:35-193 and `.github/workflows/isolate.yml`. `tests/unit/test_quarantine.py` tests the marker itself, using pytester.
- **Mutation testing.** mutmut changes the code in small ways (each change is a "mutant") and checks that some test then fails. A mutant that survives points at a blind spot in the tests. mutmut runs with `-m "not browser"`, skips one timing test, and does not mutate the vendored `htmlparser.py`. *Where:* `[tool.mutmut]` in pyproject.toml:175-214, `.github/workflows/mutation.yml`, and the local working copy `mutants/`.
- **Fence (browser tests).** `page.route("**/*", fence)` lets requests to the test server through and aborts everything else, recording each one in `live.outside`. The teardown of the `signed_in` fixture asserts `live.outside == []` (browser/conftest.py:176-198).

## Module map (every file in scope: path, line count, one-line role)

`src/sci2audio/testing/`:
- `__init__.py` (54): the public exports. Its docstring says nothing here imports pytest or Hypothesis and nothing in the program imports it.
- `documents.py` (275): `make_document`, which builds a valid `Document` from blocks or (kind, text) pairs with tags, sections, pages and pictures; and `rebuilt_from_script`, which builds the document as it reads after the edits.
- `text_steps.py` (409): the text-step conformance suite (`check_text_step`, `text_step_problems`, `ConformanceError`), `no_network`, `NetworkUsedError` and `SAMPLE_DOCUMENTS`.
- `voices.py` (194): the voice-engine conformance suite (`check_voice_engine`).
- `regression.py` (278): loads, checks and renders the TOML regression cases (`load_cases`, `run_case`, `render`, `read_twice`, `cut_twice`, `diff`). Its docstring still says "English" but it also loads `german.toml`.
- `settle.py` (469): the settle check (`settle_check`, `SettleReport`, `Disagreement`).
- `labels.py` (478): the check for where the figure-label rules disagree (`label_check`, `describe_labels`, `LabelReport`).

`tests/`:
- `conftest.py` (247): Hypothesis profiles, quarantine, time limit, PDF read cache.
- `unit/`: 232 test files, 24 helper modules (for example `pdf_maker.py`, `epub_maker.py`, `sentence_metric.py`, `audio_fakes.py`, `web_helpers.py`) and 24 `.ambr` snapshots.
- `integration/`: 6 test files plus `prepare_models.py`; uses the real Kokoro voice and whisper. 22 `slow` markers and 3 `benchmark` markers; a few pure helper tests are unmarked.
- `browser/`: `conftest.py` and 39 test files (Playwright).
- `regression/`: `english.toml`, `german.toml`, `line-end-hyphens-en.toml`, `line-end-hyphens-de.toml`.
- `sentences/`: 9 sentence files (7 from corpus files, plus `stress-en.txt` and `stress-de.txt`), `known-errors.toml` and a README.
- `stress/`: 34 `.txt` files, 34 `.expect.md` sidecars, a README and `LICENSES.md`.
- `corpus/`: 8 papers, 1 EPUB, 2 `.md`, 2 `.txt`, 13 truth TOMLs plus a README, and `LICENSES.md` (28 files).
- `fixtures/`: `broken/password-protected.pdf`, 3 font subsets (arimo, cousine, tinos), `kokoro-vocab.json` and a README.

Scripts:
- `scripts/corpus_diff.py` (115): runs `sci2audio script` on every sample here and at a ref, then compares the outputs.
- `scripts/second_run.py` (49): prints SAME or DIFF for a text's first and second run.
- `scripts/settle_check.py` (60): prints SETTLED or DISAGREES for each text.
- `scripts/label_check.py` (52): lists the label-rule disagreements in each document.
- `scripts/speed.py` (813): measures voice and job speed and writes a `sci2audio-speed` JSON file.
- `scripts/precheck.sh` (37): the checks before a PR.

Docs and rules:
- `.claude/rules/tests.md`: the test rules, including the "Time limit" section that conftest parses.
- `docs/agents/first-of-its-kind.md`: what each new kind of code must bring with it.
- `docs/listening-tests/template.md` (38 lines) and `1.0.0.md` (50 lines).

`mutants/`: mutmut's working copy. It is gitignored (`.gitignore:31`) and takes 137 MB locally.

## Data shapes (the important dataclasses / JSON / file formats with their real field names)

- **Regression case (TOML `[[case]]`)**, as documented in the docstring at `regression.py:5-16`.
  - Allowed case keys (`_CASE_KEYS`, regression.py:60-63): `id` (kebab-case, unique), `audit`, `issue`, `goal`, `language` (default `"en"`), `blocks`, `sections`, `switched_off`, `expected`, and the optional `utterances`.
  - Allowed block keys (`_BLOCK_KEYS`, regression.py:64): `kind`, `text` or `runs`, `role`, `label`, `describes`, `page`, `pictures`.
  - Section keys: `title`, `level`, `start`, `end`.
  - A run is a string, `{ sup = "1" }`, or `{ text, tags }`.
- **`Case` dataclass** (regression.py:68-80): `id`, `audit`, `issue`, `goal`, `document`, `expected: tuple[str, ...]`, `utterances: tuple[str, ...] | None`, `switched_off: frozenset[Category]` (default `DEFAULT_SWITCHED_OFF`).
- **`Edit`** (`core/edits.py:47-57`):
  - Fields: `span: Span`, `kind: EditKind`, `reason`, `step`, `replacement=""`, `to: Span | None = None`.
  - The constructor rejects an empty reason or step id, and it also checks kind-specific rules.
  - **`EditKind`** values (edits.py:39-43): `remove`, `replace`, `pause`, `ask`, `move`.
  - **`Span`** is (block, start, end) (`core/document.py:131`).
- **Truth file (TOML) for papers.**
  - Keys: `file`, `drafted_from`, `title`, `pages`, `columns`, `nested_columns`, `headings [{level, text}]`, `footnotes [{page, marks}]`, `tables`, `figures`, `algorithms`, `formula_numbers`, `unnumbered_formulas`, `code_blocks`, `[[verbatim]] {where, page, text}` (3 to 7 entries), and `furniture [{kind, pages, text}]`.
  - `where` is one of `plain`, `column-break`, `page-break`, `hyphenation`, `footnote-mark` or `inline-maths`.
  - `furniture.kind` is one of `running-head`, `page-number`, `line-number`, `side-stamp`, `footer`, `sidebar` or `contents`.
  - The EPUB has its own keys (`chapters`, `endnotes`), and so do the own samples (`headings`, `footnotes`, `tables`, `code_blocks`, `figures`, `formulas`, `verbatim`).
  - Source: `tests/corpus/truth/README.md`.
- **Line-end hyphen table**: `[[paper]] name, hyphens = [[before, after, "join"|"keep"|"none"]]`, plus `[[miss]]` tables (`line-end-hyphens-en.toml:1-14`).
- **`known-errors.toml`**: `[floors.en]` and `[floors.de]`, each with `precision` and `recall`; then `[[error]]` entries with `file`, `kind` (FP or FN), `at`, `class`, `issue` and `why`.
- **`SettleReport`** (settle.py:81-96): `disagreements`, `blocks`, `steps`, `first_round`, `extra_round`, `problems`.
- **`Disagreement`** (settle.py:60-79): `step`, `others`, `span`, `was`, `would_be`.
- **`ConformanceError(AssertionError)`** carries `.problems: tuple[str, ...]` (text_steps.py:50-56).
- **Speed JSON**:
  - Top-level keys: `format` (`"sci2audio-speed"`), `version` (1), `date`, `machine`, `versions`, `app_device`, `options`, `voice`, `job`, `network_attempts`, `budget`, `markdown`.
  - These were read from the untracked `speed-20261114T074549.json` at the repo root.
  - By default `speed.py` writes `speed-<date and time>.json` into the current folder (`json_target`).
- **syrupy `.ambr`**: a `# name: test_…[param]` line followed by an indented `'''` quoted block, with entries separated by `# ---`. Example: `test_the_script_is_as_recorded[acl2023-hardt-ellipsis]` in `test_app_corpus.ambr`, which holds a listening script that starts "sci2audio listening script / Source: acl2023-hardt-ellipsis.pdf".

## Concrete examples (at least 4 REAL examples taken from the code, tests or fixtures: input -> output, quoted exactly)

1. **Statistics** (english.toml, case `statistics`, lines 186-196).
   - Input: `"A total of n = 35 studies met the criteria. The mean age was M = 4.2 (SD = 1.1) years; the effect was significant (p < .05, 95% CI [1.2, 3.4])."`
   - Expected: `"A total of n equals 35 studies met the criteria. The mean age was M equals 4.2 (SD equals 1.1) years; the effect was significant (p less than .05, 95% confidence interval 1.2 to 3.4)."`
   - The case's `goal` says "p less than point zero five", but `expected` keeps ".05". The goal is a note; `expected` is the output the test enforces.
2. **Units** (case `units`). `"Doses of 3.5 mg/kg were given at 37 °C."` → `"Doses of 3.5 milligrams per kilogram were given at 37 degrees Celsius."`
3. **URLs and e-mail** (case `url-and-e-mail`). `"Data are available at https://doi.org/10.1007/s10578-016-0626-7 and www.example.org/data. Contact: j.doe@uni-example.edu."` → `expected = ["Data are available."]` and `utterances = ["Data are available."]`.
4. **Line-end hyphens** (case `line-end-hyphens`). `"Exposure to trauma may interfere with infants' normal develop-\nment and cause diffi-\nculties in emotional pro-\ncessing."` → `"Exposure to trauma may interfere with infants' normal development and cause difficulties in emotional processing."`
5. **Large number** (case `large-number`). `"Approx. 1,234 participants were enrolled."` → `"Approximately 1,234 participants were enrolled."` The number is left for the voice to say.
6. **Conformance suite catching a bad step** (`test_the_suite_catches_each_kind_of_bad_step`, test_textprep_conformance.py:128-145).
   - A step that tries the network produces `"tried to reach the network: create_connection"`.
   - A step that returns a tuple produces `"find must return a list of Edit, got tuple"`.
   - A step that is not idempotent produces a problem that starts `"not idempotent"`.
7. **Stress sidecar** (`tests/stress/en-12-statistics.expect.md`, row 3). The printed text `reliable, t(34) = 2.1, p < .05, and` has the expected reading "t of 34 equals 2.1, p less than .05" and the status `handled: statistics`.
8. **Known sentence error** (`known-errors.toml`). The entry has `file = "stress-en"`, `at = "done in the U.S. | Researchers in Canada did"`, `kind = "FN"`, `class = "abbreviation"` and `issue = 477`, with a `why` that starts "kept on purpose (D-744)". The reason: cutting there would also cut "U.S. Census Bureau".
9. **Line-end hyphen truth** (`line-end-hyphens-en.toml`, paper `acl2023-chi-plue`). The row is `["infor-", "mation", "join"]`. The file's header also explains the "keep" case `"pre-" / "training"` and the "none" case.

## Numbers (real counts measured by you: files, lines, rules, tests, etc., each with how you measured)

Test function counts come from grep for `def test_` lines. Parametrize expands them into many more collected tests at run time.

- **Test files and functions** (`find -name 'test_*.py'`; `grep -cE "^\s*(async )?def test_"`; lines cover all `.py` files in the folder):

  | Folder | Files | Functions | Lines |
  |---|---|---|---|
  | unit | 232 | 5,115 | 112,674 |
  | browser | 39 | 285 | 11,577 |
  | integration | 6 | 28 | 1,328 |
  | **Total** | 304 `.py` files under `tests/` | **5,428** | **125,826** |

- **Unit tests by area prefix** (files / functions):

  | Prefix | Files | Functions |
  |---|---|---|
  | textprep | 41 | 992 |
  | web | 40 | 937 |
  | app | 36 | 688 |
  | layout | 21 | 671 |
  | extraction | 18 | 627 |
  | cli | 10 | 161 |
  | output | 9 | 140 |
  | voices | 8 | 104 |
  | core | 5 | 77 |
  | ci | 1 | 77 |

  The other 43 files have smaller prefixes, for example audiobook (6), captures (5) and testing (3).
- **Source size:** `src/` has 61,944 Python lines; `src/sci2audio/testing/` has 2,157.
- **Regression cases** (`grep -c '^\[\[case\]\]'`): english.toml has 403 (5,989 lines) and german.toml has 324 (5,301 lines).
- **Hyphen rows:** 495 English rows over 7 papers, with 7 `[[miss]]` tables; 38 German rows over 1 paper.
- **Snapshots:** 24 `.ambr` files, one for each of 24 unit test files, with 28,950 lines in total (`wc -l`). The largest is `test_extraction_corpus.ambr` at 768,403 bytes.
- **Corpus:** 28 files and 3.5 MB (`du -sh`; the papers are 2.9 MB). The 13 truth TOMLs total 1,000 lines and hold 56 `[[verbatim]]` entries and 133 furniture rows.
- **Property tests:** 209 `@given` decorators in 81 files.
- **Marker uses** (`grep pytest.mark.X`):

  | Marker | Uses | Files |
  |---|---|---|
  | slow | 35 | 14 |
  | benchmark | 21 | 18 |
  | deep | 5 | 4 |
  | every_pdf_read | 10 | 6 |

- **Live quarantines: 2.**
  - `browser/test_keyboard.py:54` (issue 1147, firefox).
  - `browser/test_listen_growing.py:104` (issue 1145, webkit).

  The other `quarantined` uses are test fixtures inside `test_quarantine.py`.
- **Built-in text steps checked by conformance:** 19 (`BUILT_IN_STEPS`, `textprep/registry.py:54-78`).
- **Conformance sample documents:** 8 (empty, furniture, paper, paper-gb, german, title, placeholders, platzhalter).
- **Sentence sets:** 9 files and 4 known errors, all in the stress sets. The floors are 1.000 for both precision and recall in en and de, and they apply to the natural sets.
- **Stress texts:** 34 (`ls tests/stress/*.txt`), 17 per language. The families are numbered 01-18; en has no 08 (German numbers) and de has no 07 (English numbers).
- **Time limit:** 30 s, with 2 exceptions (tests.md).
- **Hypothesis examples:** dev 50, ci 100, nightly 2,000.
- **Whisper word error rate (WER) limits:** 0.10 for the round-trip (`WER_LIMIT`), and 0.25 for units and for statistics (`integration/test_voice_kokoro.py:36, 221, 271`).
- **Mutants:**
  - `mutation.yml` says "about 43,000".
  - The local `mutants/` holds 137 `.meta` files that list 61,793 mutant keys, all with a `None` exit code (tallied with a small Python read of the JSON).
- **Git history:** 526 of 594 commits touch `tests/` (`git log --oneline -- tests | wc -l`).

## Design decisions and their reasons (cite D-numbers, ADRs, issue numbers, docs/decisions files when the code or docs name them)

- **D-58** (testing strategy, 2026-11-10).
  - pytest is the one runner.
  - The toolset: syrupy, Hypothesis, plugin conformance suites, FastAPI TestClient with Schemathesis (`tests/unit/test_web_schemathesis.py`), fault injection, Playwright with axe-core, Dependabot with pip-audit, CodeQL with Ruff `S`, actionlint with zizmor, the nightly whisper round-trip, and the listening test and screen-reader pass.
  - The "first of its kind" rule ties each method to the PR that first needs it.
- **D-60.**
  - No output of the old program is used as an answer key.
  - There are three kinds of reference data: truth files, snapshots and regression cases.
  - Audio gets no golden files; the whisper round-trip checks it instead.
  - It is amended by **D-719** for sentence truth files: a review thread checks every disagreement plus 100 random boundaries per language.
  - `tests/sentences/README.md` (under D-719) adds that sentence files are drafted with `pdftotext` and never from sci2audio output, "so the truth does not copy the rules it tests".
- **D-63** (cited in the truth README). The truth describes the *reading result*, which is the layout stage's job, not what extraction finds.
- **D-69.** A golden-file change is always critical, and `.github/labeler.yml` labels it `risk:high`. The reason, from the decision log: "the PR author sets the labels, so a label alone must not decide whether Colin sees a change."
- **D-76.** A PR that first adds a layout module must bring three things: truth tests, a block-level golden file, and property tests that check "never fails on any `Content`, every item in exactly one block". An example is `test_layout_never_fails_and_keeps_every_line` (test_layout.py:1229).
- **D-257.** axe-core fails on *any* WCAG A or AA violation, plus serious or critical best-practice findings, in light and in dark colours. The reason given: "stricter is cheap on new code". It runs on the tags `wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa` and `wcag22aa` (browser/conftest.py:204).
- **D-259.** The browser tests use a real server on 127.0.0.1 with a fake voice, a fake download from `https://example.test/…` and real ffmpeg. Any request outside that server is aborted and fails the test.
- **D-374 / D-682 / D-739.**
  - D-374: quarantine the same day, with a linked issue.
  - D-682 replaced a WebKit quarantine with a fix. Its lesson: before quarantining a flaky test, run it alone 40 or more times per browser.
  - D-739: quarantine first, isolate afterwards, and fix before the release.
- **D-577** (cited in the code for the second-run rule; in the decision log, D-577 is the textprep v1.2 batch plan from the "second-run reading issues" thread). Every regression case must read the same on a second run.
- **D-581.** PDFs are read in a child process. conftest caches reads per worker because each read costs about 0.2 s.
- **D-595.** Conformance also runs with every category switched off.
- **D-710.** The conformance check for an edit *inside* a placeholder is "drawn by behaviour, not by step identity", with "no built-in exemption list". Such an edit must be idempotent on the step's own output.
- **D-715 / D-719.** The sentence-boundary programme: a metric with a ratchet of known errors and floors.
- **D-759 / #1134.** pyproject cites D-759 for the `deep` marker. #1134 is the rule that lets loops over sample documents take a small fixed set under the `ci` and `dev` profiles and every sample nightly. Golden files, the English regression cases and the conformance suite's default are never sampled.
- **#1020.** The time limit lives in prose in `tests.md` and conftest parses it, "so the rule a person reads is the rule CI applies". The 30 s figure is 1.7 times the 17.8 s worst case measured in 6 runs of `main`.
- **#1093 / #633 / #175 / D-777.**
  - mutmut deselects the linear-time check, because mutmut's "trampolines distort" its timing: it failed at 32.5 against 32 (#1093).
  - mutmut does not mutate the vendored CPython `htmlparser.py` (#175, D-777, #633).
  - mutmut skips the browser tests.
- **ADR 0001** (`docs/adr/0001-integration-branch.md`). Tests run after the merge, on `integration`. Only that full run retries a failed test once (`-p rerunfailures`), and "Nothing else reruns tests, so flakes stay visible everywhere else."
- **`.claude/rules/project.md` (citing D-714).** A change that can affect output is judged with `corpus_diff.py` on a local merge of `integration`: every output file not expected to change stays byte-identical. In the decision log, D-714 itself is a governance-audit entry.

## Diagram ideas (2-4 diagrams that would explain this area: list nodes and arrows precisely so someone can draw them)

1. **When each check runs (timeline swimlanes).** Lanes: *Local*, *PR gate*, *integration full run*, *Nightly*, *By hand*, *Release*.
   - Local: precheck.sh (ruff → format → lint-imports → deptry → pyright → fast pytest).
   - PR gate (`gate.yml`): jobs lint, licences, security, types, breaker → gate-passed. No tests run here.
   - Full run: fast suite as 3 Linux shards with `--time-limit`, plus macOS whole, Windows whole and py3.13, with one in-pytest rerun; browser as 3 Chromium shards. Then an arrow "green → promote `main`".
   - Nightly: slow-tests (Kokoro + whisper, 3 systems), property-deep (nightly profile, `hypothesis or deep`), fast-py313, browsers (Chromium, Firefox, WebKit on Linux plus WebKit on macOS, 2 shards each), benchmarks + speed.py --quick, pr-wait.
   - By hand: mutation.yml, isolate.yml.
   - Release (Colin): listening test, screen-reader pass, ZAP, mutation run, speed numbers.
2. **Three kinds of golden file.**
   - Corpus file (PDF/EPUB/MD/TXT) → [hand: Claude drafts, Colin checks] → truth TOML → compared by the extraction and layout tests.
   - Corpus file → program → syrupy `.ambr` → `--snapshot-update` → diff explained in a `risk:high` PR.
   - Hand-written TOML case (blocks + expected) → `load_cases` → `run_case` → `render` == `expected`, and also `read_twice` (first == second).
   - All three point into a box "PR diff Colin reads". The labeler sets `risk:high` on `tests/corpus/**`, `tests/unit/__snapshots__/**` and `tests/regression/**`.
3. **Conformance suite flow** (`text_step_problems`).
   1. `step_problems(step)` (attributes).
   2. Filter the documents by `step.handles(language)`.
   3. For each of the 8 docs × {nothing off, every category off}:
      1. `_find` under `no_network`.
      2. `_edit_problems` (step id, ask, `check_edits`, move/stage, whole block).
      3. `_find` again (same edits?).
      4. `apply_edits` → `rebuilt_from_script`.
      5. `_find` on the output, then `_edit_problems`.
      6. Compare `_rendered` before and after (idempotence).
      7. `_inside_placeholder_problems` (D-710).
   4. Collect the problems list → `ConformanceError`.
4. **corpus_diff.py.**
   1. A "ref" node (default `origin/main`) → `git worktree add --detach` into a temp folder.
   2. Two parallel arms (ThreadPoolExecutor, 2 workers): "this checkout's src" and "ref's src", both run with *this* Python through `PYTHONPATH`.
   3. Each arm runs `python -m sci2audio.cli script <sample> -o OUT --work-folder … --ignore-settings -q` for the 13 samples, writing into `here/` or `ref/`.
   4. `compare` checks byte equality per file and reports any file found on one side only. For a differing `.script.txt` it shows up to 12 changed lines.
   5. Result: "identical: all N output files" (exit 0), or "differs: …" / "failed: …" lines (exit 1). Exit 2 if the ref cannot be checked out.
   6. Side arrow: "worktree remove --force" in `finally`.

## Surprising or easy-to-misunderstand things

- **"5,428 tests" undercounts.** Parametrize multiplies them. For example:
  - One function in `test_textprep_regression.py` runs every one of the 403 English cases, and `test_textprep_regression_german.py` runs the 324 German ones.
  - Conformance runs once per step for all 19 built-in steps.
- **The PR does not run the tests.** Since ADR 0001, a PR into `integration` gets only the gate. The fast suite, browser and three-system runs happen *after* the merge, unless the PR has the `ci:full` label. The docstring of `tests/browser/conftest.py` (lines 3-6) still says "Chromium on every PR", which is out of date against `.claude/rules/tests.md`.
- **Two different "stress" things exist.**
  - `tests/sentences/stress-en.txt` and `stress-de.txt` *are* scored by the sentence metric, and all 4 known errors are in them.
  - `tests/stress/*.txt` (34 texts) are *not* scored at all; they are for listening exploration only.
- **The `goal` field of a regression case is not checked.** Only `expected` is enforced. The statistics case's goal ("point zero five") differs from its `expected` (".05").
- **What "Third-party texts never enter the repo" (CLAUDE.md) covers.** The corpus holds 7 CC BY 4.0 papers, 1 CC0 paper and a public-domain EPUB, each with attribution in `tests/corpus/LICENSES.md`. `.claude/rules/licences.md` allows these licences, so in practice the rule is applied to texts that may not be shared. The sentence files quote the corpus papers with attribution.
- **The PDF cache in conftest changes how tests behave.** Most tests never start a real child process for a PDF they have already read. Only `every_pdf_read` and `benchmark` tests always do.
- **`src/sci2audio/testing/` ships inside the package, but the program never imports it.** It sits beside `app` in the layers. A lint-imports contract forbids `sci2audio.cli` and `sci2audio.web` from importing it (pyproject.toml:242-246). It must not import pytest or Hypothesis, which a test checks (`test_the_testing_package_imports_neither_pytest_nor_hypothesis`, test_textprep_conformance.py:488).
- **Settle and label checks are measurements, not gates.** Their docstrings say nothing in the program calls them and they change no output. `labels.py` swaps layout's private functions for the whole process, so two checks, or a check and a build, must not run at once. `no_network` is likewise not thread-safe.
- **The local `mutants/` folder is a leftover, not results.**
  - It is a 137 MB copy of src, tests, scripts, docs, governance, packaging, `.github` and the root files, last changed 28 Nov.
  - It has no `.claude/` folder, so it comes from before `.claude/rules/` was added to `also_copy`.
  - All 61,793 mutants in it have a `None` result, so that local run never finished.
  - Real mutation results come from the job summaries of `mutation.yml`.
- **No coverage tool is configured.** `pyproject.toml` has no coverage section and no coverage dependency; mutation testing does that job.
- **The time limit applies only on the Linux CI shards.** Locally, and on macOS, Windows and py3.13, no test fails on time. Separate pytest-timeout ceilings set per module (for example 60 s, 120 s or 180 s) apply everywhere.
- **A quarantine's `browser=` value is strict.** A typo there would quarantine nothing, so the run refuses it at collection (conftest.py:162-165).
- **The listening-test template asks for 13 paragraphs**: rows 1 to 10 in English and rows 11 to 13 in German, "added for 1.1.0". The only filled-in test, 1.0.0, used 10 paragraphs with no per-row scores. It opened issues #280, #285, #286, #295 and #296, and the screen-reader pass opened #314.
- **Speed output lands in the current folder.** `speed.py` writes `speed-<date and time>.json` where it runs unless `--json` says otherwise. An untracked `speed-20261114T074549.json` sits at the repo root now.

## Corrections made

- **precheck.sh**: added the exact pytest flags (`-q -p no:cacheprovider -n auto`) and corrected the line references (19-37).
- **pytest config**: added the full `addopts` and `testpaths`.
- **Hypothesis profiles**: added that `ci` also sets `deadline=None` and suppresses too_slow, and that `nightly` sets `deadline=None`.
- **Benchmark skip**: it covers `--benchmark-disable` too, not only xdist.
- **PDF cache**: the key also includes the target; reads of page regions (`extra`), unreadable paths and cancelled reads bypass the cache.
- **Time limit**: added the `ci.yml:233` source and that an already-failed test is not failed again for time.
- **Full run**: added `--snapshot-warn-unused` and that only it reruns once.
- **Nightly**: `slow-tests` runs on three systems, and the browsers job includes WebKit on macOS. Renamed the Python 3.13 job to `fast-py313` and noted `--device cpu` for speed.py.
- **isolate.yml**: runs = 40 by default, runners 2 by default (up to 4), stop/full modes.
- **Helper modules in `tests/unit/`**: 24, not 26 (`find ! -name 'test_*'`).
- **Snapshot users**: "33 unit test files use the snapshot fixture" was unconfirmed. The 24 `.ambr` files match 24 test files; other files use "snapshot" in a different sense.
- **Integration tests**: not "all slow". There are 22 slow and 3 benchmark markers, and some unmarked helper tests (for example `test_edit_distance_counts_word_changes`).
- **Stress texts**: 17 per language (numbered 01-18 with one gap each), not "18 families each".
- **Sentence floors**: they apply to the natural sets only, and all 4 known errors are in the stress sets.
- **Corpus licences**: 7 CC BY 4.0 papers plus 1 CC0 paper (Liu). Added the test_corpus check for the own Markdown and text samples.
- **Conformance**: added that built-in steps run with `allow_ask=False`, the whole-block and move checks, and that "the same output twice" really means the same edits for the same input.
- **Voice conformance suite**: added it as a key concept.
- **SECOND_RUN_EXCEPTIONS**: corrected the lines to 27-38, and added that there are two entries running as strict xfail.
- **Line references**: fixed browser/conftest.py (53-56; fence 176-198; docstring lines 3-6), Edit (47-57), EditKind (39-43) and the settle dataclasses.
- **D-682**: its lesson is "run it alone 40 or more times per browser before quarantining", not "fix rather than quarantine when the cause is known" (decision log).
- **D-69 quote**: completed it ("…must not decide whether Colin sees a change").
- **D-577**: in the log it is the textprep v1.2 batch plan from the second-run thread; it is cited in the code for the second-run rule. The wording now says so.
- **D-714**: in the decision log it is a governance-audit entry; the corpus-comparison rule comes from project.md, which cites it. Reworded.
- **D-60 / D-719**: the decision log says D-719 amends D-60 with a review-thread check. The pdftotext detail comes from the sentences README. Separated the two.
- **D-58**: added the remaining toolset items (Dependabot, pip-audit, CodeQL, actionlint, zizmor).
- **D-759 / #1131**: removed #1131, which is the CI-speed issue, not sampling. Put #1134 with its exact scope.
- **mutmut**: added that it runs with `-m "not browser"` and added #175 and D-777 for htmlparser.
- **Local `mutants/`**: it does not contain `.claude/rules` (its run predates that `also_copy` entry). It does contain `.github`, governance and packaging.
- **Layer rule**: added the lint-imports contract that forbids cli and web from importing `sci2audio.testing`, with the test's location.
- **pytest-timeout**: added the per-module ceilings (a plugin that is used but was missing from the brief).
- **Speed JSON**: added that the default output goes to the current folder (`json_target`).
- **Example line numbers**: replaced the drifting english.toml line numbers with case ids. Noted that the regression module's docstring says "English" though it also loads the German file.
- **Listening tests**: added that the screen-reader pass opened #314.
