## One-paragraph summary

The textprep stage (`src/sci2audio/textprep/`) turns an extracted `Document` into what the voice says. It is built from **text steps**. Each step is one rule, such as "page numbers are not read" or "a ligature ﬁ is read as fi". A step never changes the text. It only proposes marked **edits**: remove this span, replace it with these words, pause here, ask the user, or move this whole block. Every edit carries a human-readable reason (D-57). The runner (`run_steps`, `runner.py:137`) runs the 19 built-in steps in a fixed coarse-to-fine order, plus any installed plugins. When two edits overlap, it keeps the earlier step's edit and records the loser as "set aside". `apply_edits` (`core/edits.py:164`) then builds the listening script as `ScriptPiece`s, and each piece points back at the original characters. Finally `cut_utterances` (`utterances.py:267`) cuts that script into sentence-sized `Utterance`s, one voice call each, with at most 400 characters per call.

## Why it exists (the problem it solves, in the user's terms)

A scientific PDF read word for word is unbearable to listen to. You would hear running heads, page numbers, "(Smith et al., 2019; Jones & Lee, 2020)", URLs letter by letter, "develop- ment" split across a line, and ligatures the voice cannot pronounce. But a tool that quietly rewrites or summarises the text cannot be trusted with science. The framework solves both problems:
- Every change is a visible proposal with a reason, such as `page furniture (running head) is not read` (`furniture.py:53`).
- You can switch changes off by category (12 categories, `steps.py:27-45`) and see them in a report.
- Read-along can always highlight the original words, because every spoken piece keeps its source span (`core/edits.py:84-94`).
- Nothing is summarised and nothing is changed silently (D-57, `docs/design/PRODUCT.md:38`).

## How it works, step by step

1. **The app sets up the steps.** `JobRunner` loads `installed_steps()` once, when the runner is made (`app/runner.py:32`). That call returns the built-in steps with the plugins merged in by stage (`plugins.py:206-230`).
2. **The app calls the stage.** `prepare_script` (`app/script.py:77`) calls `run_steps(document, StepContext(language=...), steps, switched_off=settings.switched_off)`.
3. **Order check.** `check_registry(steps)` (`registry.py:81`) raises `ValueError` in three cases:
   - a step's attributes are invalid (`step_problems`, `steps.py:147`);
   - two steps share an id;
   - a block step comes after an inline step, or a move step comes before either.
4. **Context.** The runner rewrites `context.switched_off` from its own argument, so every step knows which categories are off (D-595, `runner.py:155`).
5. **Inline code map.** `inline_code(document)` (`runner.py:244`) finds runs tagged `code` that are outside `pre`, not hidden, and not only links.
6. **Each step in order** (`runner.py:168-196`):
   - If `step.handles(language)` is false, the step's id goes to `not_run`.
   - `_proposed()` (`runner.py:200`) calls `step.find(document, context)`. It then checks four things: the result is a list of `Edit`; each edit names this step's id; the step's own edits don't overlap (`check_edits`); and moves come only from move steps. For a block step, it also checks that each edit covers its whole block (`whole_block`).
   - Any exception becomes a `StepProblem` and drops that step's edits. With `strict=True` (used in tests) it raises `StepError` instead (D-111).
   - Inline edits that touch inline code are dropped. The one exception is the line-end hyphen join (`_layout_join`, `runner.py:290`).
   - Each surviving edit gets an `Outcome`:
     - `SWITCHED_OFF` if its category is off;
     - `SET_ASIDE` with `won_by` if `_Accepted.overlapping()` finds an earlier accepted edit, or a block-stage edit that claimed the block;
     - otherwise `ACCEPTED`.
7. **Result.** A `StepRun` (`runner.py:95`) holds `outcomes`, `problems`, `not_run` and `plugins`.
8. **Script.** `StepRun.script()` calls `apply_edits(document, accepted)` (`core/edits.py:164`):
   - kept text becomes a piece with its own span;
   - `REPLACE` becomes a piece with the replacement text;
   - `PAUSE` becomes an empty piece with `pause=True`;
   - `REMOVE` produces nothing;
   - `ASK` keeps the original text;
   - `MOVE` puts the moved block's pieces at the target position (`_inserted`, `core/edits.py:213`).
9. **Chapters.** `app/script.py:93-98` keeps the pieces of each chosen chapter. A moved block counts toward the chapter where it is read (`run.read_at`).
10. **Utterances.** `cut_utterances(document, pieces, max_chars=400)` (`utterances.py:267`):
    - `_runs` groups pieces by block and splits at pauses;
    - `_sentences` finds sentence ends with the abbreviation, initial and opener rules;
    - `_leading` joins "nothing to say" fragments onto the next sentence;
    - `_fitted` splits over-long sentences at ranked cut points (`_rank`, `_place`);
    - `_utterance` folds white space (`spoken_text`) and maps the result back to an original `Span`.
    A code block is cut per printed line instead (`_lines`).

## Key concepts

- **Text step** (`TextStep`, `steps.py:120`). An abstract class. Its attributes are `id` (kebab-case), `languages` (`("en","de")` or `("*",)`), `category`, `stage` and `api_version` (default `TEXT_STEP_API = 1`). It has one method, `find(document, context) -> list[Edit]`. It must not change anything, reach the network, or depend on anything but its arguments.
- **Edit** (`core/edits.py:47`). A frozen dataclass. `__post_init__` enforces its shape:
  - every edit needs a non-blank `reason` and `step`;
  - `REMOVE` needs a non-empty span and no replacement;
  - `REPLACE` needs a replacement (on an empty span it inserts text);
  - `PAUSE` needs an empty span;
  - `MOVE` needs a non-empty span and a `to` position in another block;
  - `ASK` may carry the step's proposal in `replacement`. Until the user decides, the original is read (`core/edits.py:43`).
- **Reason field.** Free text that a person reads in the report. Examples: `hyphen at a line end kept, read as one word: "{word}" ({why})` (`hyphens.py:259`) and `{what} is not read; a short notice is read instead (D-55)` (`placeholders.py:128`).
- **Stage** (`steps.py:79`).
  - `BLOCK`: every edit covers a whole block. Once accepted, such an edit "claims" the block, so no later edit in it is used, not even a pause at its edges (D-105).
  - `INLINE`: edits inside a block.
  - `MOVE`: whole-block moves only. Move steps run last, so a move never blocks a rule about the text.
- **Category** (`steps.py:27`). 12 fixed values with labels (`_LABELS`). Every category is on by default except `FOOTNOTE_TEXTS`; turning that one *on* removes all footnotes (`DEFAULT_SWITCHED_OFF`, `steps.py:74`).
- **Overlap rule** (`core/edits.py:97`, `runner.py:318`). Two edits overlap if they share a character, if a position lies strictly inside the other span, or if both are marks at the same position. The earlier step wins (Q15, D-105).
- **ScriptPiece** (`core/edits.py:84`). `text`, `span` and `pause`. This is the listening script, and it maps back to the page.
- **Utterance** (`utterances.py:204`). `text`, `span`, `pause` and `continues`. One voice call. `continues=True` marks the second and later parts of a sentence cut for length, which get no sentence pause (D-116).
- **Placeholder notice** (`placeholders.py`). Formula, table, figure and code blocks get one whole-block `REPLACE` with a notice such as "Table 2 is skipped.". The wording comes from `Wording` (`wording.py:22`), which has English and German rows.
- **Reading / second run** (`readings.py`, `GLOSSARY.md:51-60`). Steps see only the *printed* text, never each other's output. For a step to read the same text the same way on a second run, it asks other steps what they would say (`readings_of`) or remove (the unread-span table `_ROWS`, `readings.py:482`).
- **Plugin guard** (`plugins.py:546`, `_GuardedStep`). A third-party step runs in a worker thread on deep copies of the document and context, with time limits. Only plain rebuilt edits come back.
- **Conformance suite** (`testing/text_steps.py:250`, `check_text_step`). Every step, built-in or plugin, is checked against 8 sample documents, with all categories on and with all off.

## Module map

| Path | Lines | Role |
|---|---|---|
| `textprep/__init__.py` | 137 | Package exports; says the stage imports only `core` |
| `textprep/api.py` | 65 | Public plugin contract: `__all__` re-exports under `TEXT_STEP_API` |
| `textprep/steps.py` | 170 | `TextStep`, `Category`, `Stage`, `StepContext`, `step_problems` |
| `textprep/registry.py` | 112 | `BUILT_IN_STEPS` order, `check_registry` |
| `textprep/runner.py` | 405 | `run_steps`, overlap settling, inline-code drop, `StepRun` |
| `textprep/plugins.py` | 689 | Entry-point loading, guard worker, time limits, GC handling |
| `textprep/utterances.py` | 855 | Sentence and length cutter, `Utterance`, `sentence_end` |
| `textprep/spoken.py` | 61 | `spoken_text` (white space folding), `unspoken`, `PAUSE_MARK` |
| `textprep/placeholders.py` | 203 | Formula, table/figure and code notice steps; `notice_read` |
| `textprep/wording.py` | 125 | Every notice and intro word, EN/DE |
| `textprep/wordlists.py` | 425 | TOML loaders: `abbreviations`, `units`, `clause_openers`, `opens_sentence` |
| `textprep/readings.py` | 1105 | Cross-step readings, unread-span table, `second_run`, `read_in_place` |
| `textprep/characters.py` | 464 | `UnicodeStep`: ligatures, maths letters, soft hyphens, invisible characters, TeX accents |
| `textprep/furniture.py` | 149 | `FurnitureStep` (block), `HiddenRunStep` (inline) |
| `textprep/hyphens.py` | 371 | `LineEndHyphenStep`, a 6-rule join-or-keep decision |
| `textprep/data/en/*.toml`, `data/de/*.toml` | 1961 (8 files) | `abbreviations`, `units`, `sentence_openers`, `clause_openers` |
| `core/edits.py` | 249 | `Edit`, `EditKind`, `ScriptPiece`, `check_edits`, `apply_edits` |
| `testing/text_steps.py` | 409 | `check_text_step`, `no_network`, `SAMPLE_DOCUMENTS` |
| `docs/plugins.md` | 292 | Plugin author guide |

The other step modules are covered in part 2: citations 3295, footnotes 1365, links 1320, numbers 974, numbers_de 1924, units 1062, statistics 882, statistics_de 273, notation 510, abbreviations 361, references 275 and slashes 265 lines.

## Data shapes

- `Edit(span: Span, kind: EditKind, reason: str, step: str, replacement: str = "", to: Span | None = None)` (`core/edits.py:48-57`)
- `EditKind`: `REMOVE="remove"`, `REPLACE="replace"`, `PAUSE="pause"`, `ASK="ask"`, `MOVE="move"` (`core/edits.py:37-44`)
- `Span(block: int, start: int, end: int)`. An empty span is a position (`core/document.py:131-143`).
- `ScriptPiece(text: str, span: Span, pause: bool = False)`
- `StepContext(language: str, switched_off: frozenset[Category] = frozenset())` (`steps.py:96`)
- `Outcome(edit, category, status: Status, won_by: Edit | None)`; `Status` is `ACCEPTED="accepted"`, `SET_ASIDE="set-aside"` or `SWITCHED_OFF="switched-off"` (`runner.py:68-83`)
- `StepRun(document, outcomes, problems: tuple[StepProblem], not_run: tuple[str], plugins: tuple[PluginInfo])`
- `StepProblem(step: str, message: str)`
- `Utterance(text, span, pause=False, continues=False)`
- `PluginInfo(step, category, distribution, version, entry_point)` and `PluginProblem(name, distribution, message)` (`plugins.py:81-97`)
- `Wording(skipped_one, skipped_many, list_comma, list_and, unnamed, formula, footnote, footnote_unnamed, reference, references, range_to, shows, label_words)` (`wording.py:22-38`)
- `Abbreviation(printed, reads, before, can_end_sentence, exact_case, before_year, after_page, after_paragraph, after_sentence, inside_citation)` (`wordlists.py:33`)
- `Unit(printed, singular, plural, length, per_only, not_before_word, gender, square_after_per)` (`wordlists.py:49`)
- Report JSON per edit (`app/report.py:495`): `category`, `step`, `kind`, `reason`, `status`, `spoken`, `original`, `said`, `chapter`, `block`, `start`, `end`, `page`, `printed_page`, plus optional `won_by` and `to`.
- Plugin entry point in `pyproject.toml`: `[project.entry-points."sci2audio.text_steps"]` with a line like `ampersand-and = "my_plugin:AmpersandStep"` (`docs/plugins.md:113-116`).

## Concrete examples

1. **Ligature** (`tests/unit/test_textprep_characters.py:28-32`). Input `"Andro\ufb00 and \ufb01ve"` gives:
   - `(Span(0, 5, 6), EditKind.REPLACE, "ff", 'ligature "ﬀ" read as "ff"')`
   - `(Span(0, 11, 12), EditKind.REPLACE, "fi", 'ligature "ﬁ" read as "fi"')`
2. **Line-end hyphens** (`tests/regression/english.toml`, case `line-end-hyphens`).
   - Input: `"Exposure to trauma may interfere with infants' normal develop-\nment and cause diffi-\nculties in emotional pro-\ncessing."`
   - Expected: `"Exposure to trauma may interfere with infants' normal development and cause difficulties in emotional processing."`
3. **Earlier step wins** (`tests/unit/test_textprep_runner.py:74-85`).
   - Document: `"Several studies (Smith, 2019) agree."`
   - Step `first` removes span 16-29. Step `second` replaces 17-22 with `"Smith and colleagues"` and pauses at 36.
   - Statuses: `("first", ACCEPTED), ("second", SET_ASIDE), ("second", ACCEPTED)`. The script renders `"Several studies agree. [pause]"`.
4. **Utterances map back to the page** (`tests/unit/test_textprep_utterances.py:536-550`).
   - Input `"Several studies (Smith, 2019) agree. Dr. Lee\ndisagrees."` plus a heading `"2 Methods"`, with three edits: remove 15-29, replace 37-40 by `"Doctor"`, pause at (1, 9).
   - Output:
     - `Utterance("Several studies agree.", Span(0, 0, 36))`
     - `Utterance("Doctor Lee disagrees.", Span(0, 37, 55))`
     - `Utterance("2 Methods", Span(1, 0, 9))`
     - `Utterance("", Span(1, 9, 9), pause=True)`
5. **Placeholder notices** (`tests/unit/test_textprep_placeholders.py:68-74`).
   - A TABLE with caption `"Table 2"` gives `"Table 2 is skipped."`.
   - A caption `"Fig. 3"` gives `"Figure 3 is skipped."`.
   - A caption `"Alg. 5"` gives `"Algorithm 5 is skipped."`.
6. **Ask reads the original** (`tests/unit/test_textprep_runner.py:149-153`). `Edit(Span(0, 0, 7), EditKind.ASK, reason="unsure", step="x", replacement="Some")` is ACCEPTED, and the spoken text still starts with `"Several studies"`.
7. **URLs and e-mail** (`english.toml`, case `url-and-e-mail`). `"Data are available at https://doi.org/10.1007/s10578-016-0626-7 and www.example.org/data. Contact: j.doe@uni-example.edu."` becomes `"Data are available."`
8. **Sentence rule** (`test_textprep_utterances.py:85-91`).
   - `"Not a cut. lower case goes on."` stays one sentence, because a lower-case word follows.
   - `"Results. 25 cases followed."` becomes `["Results.", "25 cases followed."]`.

## Numbers

| What | Count | How measured |
|---|---|---|
| Built-in steps | 19 | Entries in `BUILT_IN_STEPS` (`registry.py:54-78`) |
| Categories | 12 | `Category` (`steps.py:34-45`) |
| Edit kinds | 5 | `EditKind` (`core/edits.py:40-44`) |
| Stages | 3 | `Stage` |
| `textprep/*.py` files | 27 | `ls \| wc -l` |
| `textprep/*.py` lines | 17,842 | `cat \| wc -l` |
| Data files | 8 TOML files, 1,961 lines | `wc -l` |
| Abbreviation entries | EN 37, DE 79 | `grep -c '^\[\[abbreviation\]\]'` |
| Unit entries | EN 93, DE 76 | `grep -c '^\[\[unit\]\]'` |
| Sentence-end abbreviations in the cutter | EN 35 | Counted in `utterances.py:100-137` |
| Regression cases | EN 403, DE 324 | `grep -c '^\[\[case\]\]'` |
| Textprep unit-test files | 41 files, 22,383 lines | `ls`, `wc -l` |
| Textprep test functions | 992 | `grep -c "def test"` |
| Tests in `test_textprep_plugins.py` | 34 | `grep -c "def test"` |
| Conformance sample documents | 8 | empty, furniture, paper, paper-gb, german, title, placeholders, platzhalter (`text_steps.py:209-241`) |
| Plugin limits | 60 s per `find`, 30 s per load, 5 s for GC cleanup | `plugins.py:71-77` |
| Utterance limits | `DEFAULT_MAX_CHARS = 400`, `MIN_PIECE = 40`, `_LONGEST_READING = 64` | `utterances.py:96,614,761` |
| Commits touching `textprep/` | 136 | `git log --oneline \| wc -l`; the first is dated 2026-11-10 |

## Design decisions and their reasons

- **D-57.** Every text rule is a step behind one interface. Steps propose marked edits and never rewrite silently, so read-along, "what changed", the switches and the report keep working. It was approved by Colin on 10 Nov (`governance/kb/decision-log.md:906`). D-109 defines the "stage" field.
- **D-61** (core data model). Choices that matter here:
  - (1) a span stays inside one block;
  - (2) edits may not overlap, not even two at one position;
  - (3) an `ask` edit reads the original until the user decides; the run never stops to ask; an answered ask becomes `replace` or `remove`;
  - (6) `apply_edits` returns `ScriptPiece`s, not a string, so audio maps back to the source.
- **D-105** (Q15). There is one fixed registry ordered coarse to fine, and the earlier step wins an overlap. Alternatives rejected: a priority number per edit ("more to get wrong") and any order with earlier-wins ("a URL edit inside a reference block would set aside the removal of the whole block"). The same entry says no built-in v1.0 step may propose `ask`, because the editable script (UC-04) does not exist yet.
- **D-150.** `unicode-clean-up` and `line-end-hyphens` run last among the inline steps. A one-character fix placed early would set aside a later rule that covers the same text.
- **D-111.** A step that fails is dropped with a problem, and the run never stops.
- **D-98.** Textprep owns the utterance cutter. Line breaks become spaces in the cutter, not edits. The input-length limit of Kokoro drives the fallback cuts.
- **D-151.** Odd Unicode spaces get no edits, because the cutter already reads every run of white space as one space.
- **D-558 / #213.** `EditKind.MOVE` plus `Stage.MOVE` read a footnote after the sentence that holds its mark. `TEXT_STEP_API` stays 1.
- **D-595.** `StepContext.switched_off` was added with a default, so `TEXT_STEP_API` stays 1.
- **D-836 / #216.** The plugin interface: the public surface is `api.py`, the entry-point name must equal the step id, and plugins run after the built-in steps of their stage, so they never override a built-in rule.
- **D-710.** An edit inside a placeholder must be idempotent on its own output. The check is drawn by behaviour; there is no list of exempt steps.
- **#854 / #913.** Inline code is read as printed. Edits that touch it are dropped, except a layout hyphen join.
- **#1515 / #1516** (`docs/decisions/2026-12-02-1516.md`). Unread spans follow the job's switches, while readings assume the default switches.
- **D-55 / D-145 / D-545.** Notices replace formulas, tables, figures and code. Their wording lives only in `wording.py`.

## Diagram ideas

1. **The main pipeline (left to right).**
   - Nodes: `Document` → `check_registry` → step loop [`handles?` → `find()` → `_proposed` validation → inline-code filter → settle] → `StepRun` → `apply_edits` → `ScriptPiece[]` → per-chapter filter (`read_at`) → `cut_utterances` → `Utterance[]` → `AudioChunk` (app).
   - Side arrows: a failure goes to `StepProblem`; a wrong language goes to `not_run`; settle branches three ways (SWITCHED_OFF, SET_ASIDE + `won_by`, ACCEPTED); `StepRun.outcomes` also feeds the report.
2. **Step order in three swimlanes**, plus a plugin slot at the end of each lane.
   - BLOCK: `page-furniture` → `reference-list` → `formula-notices` → `table-figure-notices` → `code-notices` → `footnote-texts`
   - INLINE: `hidden-runs` → `links` → `citations` → `footnotes` → `affiliation-marks` → `statistics` → `numbers` → `units` → `abbreviations` → `slashes` → `unicode-clean-up` → `line-end-hyphens`
   - MOVE: `footnote-places`
3. **Edit anatomy.** Draw the printed block `"Several studies (Smith, 2019) agree. Dr. Lee"` with brackets under spans. REMOVE at 15-29 shows nothing; REPLACE at 37-40 shows "Doctor"; PAUSE at an empty position shows ⏸; ASK shows the original kept plus a "?" badge; MOVE shows a whole footnote block arrowed to a position after a sentence end in another block. Under each, show the resulting `ScriptPiece`.
4. **The plugin guard.**
   - Entry point `sci2audio.text_steps` → `_load` (worker thread, 30 s) → `_made` checks (callable, `TextStep`, declares `api_version`, `step_problems`, plain copies, name equals id, id not built-in) → `_GuardedStep`.
   - At run time: `find` → worker (60 s) on a `deepcopy` of the document → compare for mutation → `_plain_edits` rebuild → GC cleanup (5 s) → back to the runner. Any failure arrow leads to `StepProblem`.

## Surprising or easy-to-misunderstand things

- **Steps never see each other's output.** Every step reads the original printed text. To read the same text the same way on a second run, it must ask `readings.py` what other steps would say or remove. That is why `readings.py` is 1,105 lines.
- **A block claims everything in it.** An accepted block-stage edit sets aside even zero-width pauses at the block's start or end (`runner.py:331-337`; test at `test_textprep_runner.py:88`).
- **Switched-off steps still run.** Their edits are listed as SWITCHED_OFF and block nothing, so the report can show what a switch would change without a second run.
- **"Footnote texts" works the other way round.** The category is off by default. Switching it on *removes* all footnotes (`steps.py:31`).
- **Built-in steps never use `ask`.** The conformance test forbids it (`allow_ask=False`, `test_textprep_conformance.py:37`). Everything else supports it:
  - the runner accepts an ask (`runner.py:9-10`);
  - `apply_edits` reads the original (`core/edits.py:206`);
  - the report says "read as printed until you decide" (`app/report.py:524`);
  - the web check page has a string for it (`web/pages.py:680`).
  I found no code that answers an ask yet. D-61 (3) says an answered ask becomes `replace` or `remove`, and that waits for UC-04. An ask reaches the user only as a report line; the pipeline never pauses.
- **There are five edit kinds, not four.** `MOVE` was added later (#213, D-558). The glossary and D-57 still list four.
- **Steps before the characters step must match printed forms.** Because the characters step runs last, earlier rules see raw ligatures, maths letters and TeX accents and must match them themselves (`registry.py:14-17`).
- **Inline-code edits leave no trace.** Edits that touch inline code are dropped silently and are not in the report. This is deliberate (`runner.py:26-27`).
- **The registry docstring is slightly out of date.** It lists a "planned order for v1.0" that does not mention the `slashes` step (#653), which now sits before `unicode-clean-up`.
- **Plugins can never override a built-in rule.**
  - A plugin cannot take a built-in id.
  - Two plugins with the same id are both left out.
  - The `api_version` that `TextStep` provides by default does not count; the plugin must declare it in its own class (`plugins.py:526`).
  - A timed-out plugin thread cannot be killed; it keeps running and its result is thrown away.
- **Network use is checked only in tests.** It is not blocked during a real job (`docs/plugins.md:149`). Only the conformance suite's `no_network()` checks it.
- **Line breaks are never edits.** The cutter folds them into spaces (`spoken.py`). Only a hyphen at a line end is an edit.
- **The cutter knows its limits.** "in the U.S. Researchers found" stays one utterance (`utterances.py:15-19`). Nothing is lost; only the pause and the change in pitch are.
- **Placeholders have a fallback.** When a notice's category is switched off, tables and figures are read as prose, while formulas and code are read exactly as printed (`placeholders.py:176-191`).
