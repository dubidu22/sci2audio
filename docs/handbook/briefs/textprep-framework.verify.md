## One-paragraph summary

The textprep stage (`src/sci2audio/textprep/`) turns an extracted `Document` into what the voice says. It is built from **text steps**. Each step is one rule, such as "page numbers are not read" or "a ligature ﬁ is read as fi". A step never changes the text. It only proposes marked **edits**: remove this span, replace it with these words, pause here, ask the user, or move this whole block. Every edit carries a reason a person can read (D-57). The runner (`run_steps`, `runner.py:137`) runs the 19 built-in steps in a fixed coarse-to-fine order, plus any installed plugins. When two edits overlap, the earlier step's edit wins and the other is recorded as "set aside". `apply_edits` (`core/edits.py:164`) then builds the listening script as `ScriptPiece`s, and each piece points back at the original characters. Finally `cut_utterances` (`utterances.py:267`) cuts that script into sentence-sized `Utterance`s, one voice call each, with at most 400 characters per call by default (`DEFAULT_MAX_CHARS`).

## Why it exists (the problem it solves, in the user's terms)

A scientific PDF read word for word is unbearable to listen to. You would hear running heads, page numbers, "(Smith et al., 2019; Jones & Lee, 2020)", URLs letter by letter, "develop- ment" split across a line, and ligatures the voice cannot pronounce. But a tool that quietly rewrites or summarises the text cannot be trusted with science. The framework solves both problems:
- Every change is a visible proposal with a reason, such as `page furniture (running head) is not read` (built at `furniture.py:53`).
- You can switch changes off by category (12 categories, `steps.py:27-45`) and see them in a report.
- Read-along can always highlight the original words, because every spoken piece keeps its source span (`ScriptPiece`, `core/edits.py:84-94`).
- Nothing is summarised and nothing is changed silently (D-57, `docs/design/PRODUCT.md:38`).

## How it works, step by step

1. **The app sets up the steps.** `JobRunner.__init__` loads `installed_steps()` once, when the runner is made (`app/runner.py:32`). That call returns the built-in steps with the plugins merged in by stage (`plugins.py:206-230`). `JobRunner.steps_for(settings)` leaves the plugin steps out when the job's `plugins` setting is false (`--no-plugins`, #667).
2. **The app calls the stage.** `prepare_script` (`app/script.py:77`) calls `run_steps(document, StepContext(language=document.language), steps, switched_off=settings.switched_off)`.
3. **Order check.** `check_registry(steps)` (`registry.py:81`) raises `ValueError` in three cases:
   - a step's attributes are invalid (`step_problems`, `steps.py:147`);
   - two steps share an id;
   - a step comes after a step of a later stage (block, then inline, then move). So a block step after an inline or move step fails, and so does an inline step after a move step.
4. **Context.** The runner replaces `context.switched_off` with its own `switched_off` argument, so every step knows which categories are off (D-595, `runner.py:155`).
5. **Inline code map.** `inline_code(document)` (`runner.py:244`) finds runs tagged `code` that are outside `pre`, not hidden or page-break markers, and not only links (`_only_links`).
6. **Each step in order** (`runner.py:168-196`):
   - If `step.handles(language)` is false, the step's id goes to `not_run`. `"en-GB"` matches `"en"`, and `"*"` matches every language.
   - `_proposed()` (`runner.py:200`) calls `step.find(document, context)` and then checks four things:
     - the result is a list of `Edit`;
     - each edit names this step's id;
     - the step's own edits don't overlap and stay inside their blocks (`check_edits`);
     - moves come only from move steps, and move steps propose only moves.
     For a block step, it also checks that each edit covers its whole block (`whole_block`).
   - Any exception becomes a `StepProblem` and drops all of that step's edits. With `strict=True` (used in tests) it raises `StepError` instead (D-111).
   - For an inline step, edits that touch inline code are dropped. The one exception is the line-end hyphen step's removal of a hyphen and line break (`_layout_join`, `runner.py:290`).
   - Each surviving edit gets an `Outcome`:
     - `SWITCHED_OFF` if its category is off. This is checked first, and such an edit blocks nothing.
     - `SET_ASIDE` with `won_by` if `_Accepted.overlapping()` finds an earlier accepted edit, or a block-stage edit that claimed the block. A move is set aside under its own rules (`_blocking_move`).
     - otherwise `ACCEPTED`.
7. **Result.** A `StepRun` (`runner.py:95`) holds `document`, `outcomes`, `problems`, `not_run` and `plugins`. Plugins that failed to load are added as problems ("plugin not loaded: …").
8. **Script.** `StepRun.script()` calls `apply_edits(document, accepted)` (`core/edits.py:164`):
   - kept text becomes a piece with its own span;
   - `REPLACE` becomes a piece with the replacement text;
   - `PAUSE` becomes an empty piece with `pause=True`;
   - `REMOVE` produces nothing;
   - `ASK` keeps the original text (`core/edits.py:206`);
   - `MOVE` leaves the moved block out of its own place and puts its pieces, with its own edits applied, at the target position (`_inserted`, `core/edits.py:213`).
9. **Chapters.** `app/script.py:93-98` cuts the pieces of each chosen chapter (`_pieces_in`). A moved block counts toward the chapter where it is read (`run.read_at`).
10. **Utterances.** `cut_utterances(document, pieces, max_chars=...)` (`utterances.py:267`):
    - `_runs` groups pieces by block and splits at pauses. A pause becomes an utterance of its own.
    - `_sentences` finds sentence ends with the abbreviation, initial and opener rules.
    - `_leading` joins "nothing to say" fragments onto the next sentence.
    - `_fitted` splits over-long sentences at ranked cut points (`_rank`, `_place`).
    - `_utterance` folds white space (`spoken_text`) and maps the result back to an original `Span`.
    A code block (`BlockKind.CODE`, read as printed when its notice is off) is cut per printed line instead (`_lines`).

## Key concepts

- **Text step** (`TextStep`, `steps.py:120`). An abstract class with these attributes:
  - `id`: kebab-case;
  - `languages`: primary tags such as `("en", "de")`, or `("*",)` for every language;
  - `category`;
  - `stage`;
  - `api_version`: defaults to `TEXT_STEP_API = 1`.
  It has one abstract method, `find(document, context) -> list[Edit]`, and a `handles(language)` helper. It must not change anything, reach the network, or depend on anything but its arguments.
- **The built-in steps, in run order** (`BUILT_IN_STEPS`, `registry.py:54-78`):
  - **Block stage:**
    1. `page-furniture` (FurnitureStep, Page furniture): removes every furniture block that has text (running heads, page numbers and so on), one edit per block.
    2. `reference-list` (ReferenceListStep, References): removes every block of a reference-list section.
    3. `formula-notices` (FormulaNoticeStep, Formulas): replaces a display formula with a notice such as "Formula 4 is skipped.".
    4. `table-figure-notices` (TableFigureNoticeStep, Tables and figures): replaces a table or figure with a notice such as "Table 2 is skipped.".
    5. `code-notices` (CodeNoticeStep, Code blocks): replaces a code block with "A code block is skipped." or "Listing 3 is skipped.".
    6. `footnote-texts` (FootnoteTextStep, Footnote texts): leaves every footnote out. Its category is off unless the user turns it on.
  - **Inline stage:**
    7. `hidden-runs` (HiddenRunStep, Page furniture): removes hidden runs and inline page-break markers. It runs first among the inline steps, so nothing inside them wins over them.
    8. `links` (LinkStep, Links): removes URLs, DOIs, arXiv ids and e-mail addresses, and repairs the sentence.
    9. `citations` (CitationStep, Citations): removes citations that are asides and reads briefly the ones the sentence needs.
    10. `footnotes` (FootnoteStep, Footnotes): removes footnote marks from the running text and introduces each note.
    11. `affiliation-marks` (AffiliationMarkStep, Footnotes): removes the affiliation marks of a paper's title block.
    12. `statistics` (StatisticsStep, Numbers and units): reads statistical notation as words.
    13. `numbers` (NumbersStep, Numbers and units): reads the numbers the voice gets wrong.
    14. `units` (UnitStep, Numbers and units): reads units after numbers as words.
    15. `abbreviations` (AbbreviationStep, Abbreviations): reads the language list's abbreviations in full.
    16. `slashes` (SlashStep, Characters): reads a slash between words as "and" (#653).
    17. `unicode-clean-up` (UnicodeStep, Characters): ligatures, maths letters, soft hyphens, invisible characters and TeX accents.
    18. `line-end-hyphens` (LineEndHyphenStep, Characters): joins a word split at a line end, or keeps a real hyphen.
  - **Move stage:**
    19. `footnote-places` (FootnotePlaceStep, Footnotes): reads each footnote right after the sentence that holds its mark.

  Plugins are slotted in after the built-in steps of their own stage, sorted by id.
- **Edit** (`core/edits.py:47-81`). A frozen dataclass. `__post_init__` enforces its shape:
  - every edit needs a non-blank `reason` and `step`;
  - only a `MOVE` may have a `to`;
  - `REMOVE` needs a non-empty span and no replacement;
  - `REPLACE` needs a replacement (on an empty span it inserts text);
  - `PAUSE` needs an empty span and no replacement;
  - `MOVE` needs a non-empty span, no replacement, and a `to` that is an empty span in another block. `check_edits` also requires that the move covers its whole block and that a block moves at most once.
  - `ASK` has no shape rule of its own. It may carry the step's proposal in `replacement`. Until the user decides, the original is read (`core/edits.py:43`).
- **Reason field.** Free text that a person reads in the report. Examples:
  - `hyphen at a line end kept, read as one word: "{word}" ({why})` (`hyphens.py:259`)
  - `{what} is not read; a short notice{shown} is read instead{why} (D-55)` (`placeholders.py:128`)
- **Stage** (`steps.py:79`).
  - `BLOCK`: every edit covers a whole block. Once accepted, such an edit "claims" the block, so no later edit in it is used, not even a pause at its edges (D-105, refined by D-128).
  - `INLINE`: edits inside a block.
  - `MOVE`: whole-block moves only. Move steps run last, so a move never blocks a rule about the text. A move that conflicts is set aside, and the block is read where it is printed.
- **Category** (`steps.py:27`). 12 fixed values, with labels in `_LABELS`. Every category is on by default except `FOOTNOTE_TEXTS`; switching that one *on* leaves all footnotes out (`DEFAULT_SWITCHED_OFF`, `steps.py:74`).
- **Overlap rule** (`core/edits.py:97`, `runner.py:318`). Two edits overlap if they share a character, if a position lies strictly inside the other's span, or if both mark the same position. The earlier step wins (Q15, D-105).
- **ScriptPiece** (`core/edits.py:84`). Has `text`, `span` and `pause`. The pieces are the listening script, and they map back to the page.
- **Utterance** (`utterances.py:204-216`). Has `text`, `span`, `pause` and `continues`, and is one voice call. `continues=True` marks the second and later parts of a sentence cut for length (D-157). The app gives those parts no pause before them (D-116).
- **Placeholder notice** (`placeholders.py`). Formula, table, figure and code blocks each get one whole-block `REPLACE` with a notice such as "Table 2 is skipped.".
  - The notice is named by the labels of the captions that describe the block, or by a formula's own number. Without either it reads "A figure is skipped.".
  - An unnamed figure with alt text adds "It shows: …".
  - The wording comes from `Wording`/`wording_for` (`wording.py:22`, `:123`), which has English and German rows.
- **Reading / second run** (`readings.py`, `GLOSSARY.md:51-62`). Steps see only the *printed* text, never each other's output. A step may need to read the same text the same way on a second run. To do that it asks:
  - what other steps would say (`readings_of`, `words_of`);
  - what other steps remove: `second_run` gives the step a view of its blocks without those "unread spans", based on the per-step table `_ROWS` (`readings.py:482`).
  Notice steps use `read_in_place` to learn how the inline steps read a caption label or alt text (#1117).
- **Plugin guard** (`_GuardedStep`, `plugins.py:546`). A third-party step runs in a worker thread on deep copies of the document and context, with time limits. Only plain rebuilt edits come back (`_plain_edits`). A plugin that changes its copy of the document fails.
- **Conformance suite** (`check_text_step`, `testing/text_steps.py:250`). Every step, built-in or plugin, is checked on the 8 sample documents in its languages, once with no category off and once with all of them off. The checks cover:
  - the step's attributes;
  - the edits' validity;
  - the same edits for the same input;
  - no network access;
  - idempotence on its own output (D-710 for edits inside placeholders).

## Module map

| Path | Lines | Role |
|---|---|---|
| `textprep/__init__.py` | 137 | Package exports; says the stage may import only `sci2audio.core` |
| `textprep/api.py` | 65 | Public plugin contract: `__all__` re-exports, numbered by `TEXT_STEP_API` |
| `textprep/steps.py` | 170 | `TextStep`, `Category`, `Stage`, `StepContext`, `StepError`, `step_problems`, `DEFAULT_SWITCHED_OFF` |
| `textprep/registry.py` | 112 | `BUILT_IN_STEPS` order, `check_registry` |
| `textprep/runner.py` | 405 | `run_steps`, overlap settling (`_Accepted`), inline-code drop, `StepRun`, `Outcome`, `Status` |
| `textprep/plugins.py` | 689 | Entry-point loading, `installed_steps`, guard worker, time limits, GC handling |
| `textprep/utterances.py` | 855 | Sentence and length cutter, `Utterance`, `sentence_end`, `DEFAULT_MAX_CHARS` |
| `textprep/spoken.py` | 61 | `spoken_text` (white space folding), `unspoken`, `PAUSE_MARK` |
| `textprep/placeholders.py` | 203 | Formula, table/figure and code notice steps; `notice_read`, `read_as_prose` |
| `textprep/wording.py` | 125 | Every notice and footnote-introduction word, EN/DE (`Wording`, `wording_for`) |
| `textprep/wordlists.py` | 425 | TOML loaders: `abbreviations`, `units`, `sentence_openers`, `clause_openers`, `opens_sentence` |
| `textprep/readings.py` | 1105 | Cross-step readings, unread-span table, `second_run`, `read_in_place` |
| `textprep/characters.py` | 464 | `UnicodeStep`: ligatures, maths letters, soft hyphens, invisible characters, TeX accents |
| `textprep/furniture.py` | 149 | `FurnitureStep` (block), `HiddenRunStep` (inline) |
| `textprep/hyphens.py` | 371 | `LineEndHyphenStep`, a 6-rule join-or-keep decision |
| `textprep/data/en/*.toml`, `data/de/*.toml` | 1961 (8 files) | `abbreviations`, `units`, `sentence_openers`, `clause_openers` per language |
| `core/edits.py` | 249 | `Edit`, `EditKind`, `ScriptPiece`, `check_edits`, `apply_edits`, `OverlappingEditsError` |
| `testing/text_steps.py` | 409 | `check_text_step`, `text_step_problems`, `no_network`, `SAMPLE_DOCUMENTS` |
| `docs/plugins.md` | 292 | Plugin author guide |

The other step modules are covered in part 2. Their sizes in lines:
- citations 3295
- footnotes 1365
- links 1320
- numbers 974
- numbers_de 1924
- units 1062
- statistics 882
- statistics_de 273
- notation 510
- abbreviations 361
- references 275
- slashes 265

## Data shapes

- `Edit(span: Span, kind: EditKind, reason: str, step: str, replacement: str = "", to: Span | None = None)` (`core/edits.py:48-57`)
- `EditKind`: `REMOVE="remove"`, `REPLACE="replace"`, `PAUSE="pause"`, `ASK="ask"`, `MOVE="move"` (`core/edits.py:37-44`)
- `Span(block: int, start: int, end: int)`. An empty span is a position (`core/document.py:130-143`).
- `ScriptPiece(text: str, span: Span, pause: bool = False)`
- `StepContext(language: str, switched_off: frozenset[Category] = frozenset())` (`steps.py:95-113`); an empty language raises `ValueError`.
- `Outcome(edit, category, status: Status, won_by: Edit | None = None)`. `Status` is `ACCEPTED="accepted"`, `SET_ASIDE="set-aside"` or `SWITCHED_OFF="switched-off"` (`runner.py:68-83`).
- `StepRun(document, outcomes, problems: tuple[StepProblem, ...] = (), not_run: tuple[str, ...] = (), plugins: tuple[PluginInfo, ...] = ())`, with `accepted`, `script()`, `moved` and `read_at(block)`.
- `StepProblem(step: str, message: str)`
- `Utterance(text, span, pause=False, continues=False)`
- `PluginInfo(step, category, distribution, version, entry_point)`, `PluginProblem(name, distribution, message)` and `LoadedPlugins(steps, plugins, problems)` (`plugins.py:80-106`)
- `Wording(skipped_one, skipped_many, list_comma, list_and, unnamed, formula, footnote, footnote_unnamed, reference, references, range_to, shows, label_words)` (`wording.py:22-38`)
- `Abbreviation(printed, reads, before, can_end_sentence, exact_case, before_year, after_page, after_paragraph, after_sentence, inside_citation)` (`wordlists.py:33`)
- `Unit(printed, singular, plural, length, per_only, not_before_word, gender, square_after_per)` (`wordlists.py:49`)
- Report JSON per edit (`_edit_data`, `app/report.py:495`). Fields: `category`, `step`, `kind`, `reason`, `status`, `spoken`, `original`, `said`, `chapter`, `block`, `start`, `end`, `page`, `printed_page`. Optional: `won_by` (step, kind and place) and `to`.
- Plugin entry point in `pyproject.toml`: `[project.entry-points."sci2audio.text_steps"]` with a line like `ampersand-and = "my_plugin:AmpersandStep"` (`docs/plugins.md:114-115`).

## Concrete examples

1. **Ligature** (`tests/unit/test_textprep_characters.py:28-32`). Input `"Andro\ufb00 and \ufb01ve"` gives:
   - `(Span(0, 5, 6), EditKind.REPLACE, "ff", 'ligature "ﬀ" read as "ff"')`
   - `(Span(0, 11, 12), EditKind.REPLACE, "fi", 'ligature "ﬁ" read as "fi"')`
2. **Line-end hyphens** (`tests/regression/english.toml`, case `id = "line-end-hyphens"`, line 49).
   - Input: `"Exposure to trauma may interfere with infants' normal develop-\nment and cause diffi-\nculties in emotional pro-\ncessing."`
   - Expected: `"Exposure to trauma may interfere with infants' normal development and cause difficulties in emotional processing."`
3. **Earlier step wins** (`tests/unit/test_textprep_runner.py:74-85`).
   - Document: `"Several studies (Smith, 2019) agree."`, plus a furniture block `"Journal 3:1-9"`.
   - Step `first` removes 16-29. Step `second` replaces 17-22 with `"Smith and colleagues"` and pauses at 36.
   - Statuses: `("first", ACCEPTED), ("second", SET_ASIDE), ("second", ACCEPTED)`, and `won_by` is `first`'s edit.
   - The first block renders as `"Several studies agree. [pause]"`.
4. **Utterances map back to the page** (`tests/unit/test_textprep_utterances.py:535-550`).
   - Input `"Several studies (Smith, 2019) agree. Dr. Lee\ndisagrees."` plus a heading `"2 Methods"`, with three edits: remove 15-29, replace 37-40 by `"Doctor"`, pause at (1, 9).
   - Output:
     - `Utterance("Several studies agree.", Span(0, 0, 36))`
     - `Utterance("Doctor Lee disagrees.", Span(0, 37, 55))`
     - `Utterance("2 Methods", Span(1, 0, 9))`
     - `Utterance("", Span(1, 9, 9), pause=True)`
5. **Placeholder notices** (`tests/unit/test_textprep_placeholders.py:65-76`).
   - A TABLE with caption `"Table 2"` gives `"Table 2 is skipped."`.
   - A caption `"Fig. 3"` gives `"Figure 3 is skipped."`.
   - A caption `"Alg. 5"` gives `"Algorithm 5 is skipped."`.
   - A table with no caption gives `"A table is skipped."`.
6. **Ask reads the original** (`tests/unit/test_textprep_runner.py:149-153`). `Edit(Span(0, 0, 7), EditKind.ASK, reason="unsure", step="x", replacement="Some")` is ACCEPTED, and the spoken text still starts with `"Several studies"`. The test step overwrites the edit's `step` with its own id.
7. **URLs and e-mail** (`english.toml`, case `id = "url-and-e-mail"`, line 40). `"Data are available at https://doi.org/10.1007/s10578-016-0626-7 and www.example.org/data. Contact: j.doe@uni-example.edu."` becomes `"Data are available."`.
8. **Sentence rule** (`test_textprep_utterances.py:83` and `:85`).
   - `"Results. 25 cases followed."` becomes `["Results.", "25 cases followed."]`, because a digit may start a sentence.
   - `"Not a cut. lower case goes on."` stays one sentence, because a lower-case word follows.

## Numbers

| What | Count | How measured |
|---|---|---|
| Built-in steps | 19 (6 block, 12 inline, 1 move) | Entries in `BUILT_IN_STEPS` (`registry.py:54-78`) |
| Categories | 12 | `Category` (`steps.py:34-45`) |
| Edit kinds | 5 | `EditKind` (`core/edits.py:40-44`) |
| Stages | 3 | `Stage` (`steps.py:90-92`) |
| `textprep/*.py` files | 27 | `ls \| wc -l` |
| `textprep/*.py` lines | 17,842 | `wc -l` |
| Data files | 8 TOML files, 1,961 lines | `wc -l` |
| Abbreviation entries | EN 37, DE 79 | `grep -c '^\[\[abbreviation\]\]'` |
| Unit entries | EN 93, DE 76 | `grep -c '^\[\[unit\]\]'` |
| Sentence-end abbreviations in the cutter | EN 35 (hard-coded); DE built from the lists | `ABBREVIATIONS`, `utterances.py:99-164` |
| Regression cases | EN 403, DE 324 | `grep -c '^\[\[case\]\]'` in `english.toml`, `german.toml` |
| Textprep unit-test files | 41 files, 22,383 lines | `tests/unit/test_textprep*.py`, `wc -l` |
| Textprep test functions | 992 | `grep -c "def test"` |
| Tests in `test_textprep_plugins.py` | 34 | `grep -c "def test"` |
| Conformance sample documents | 8 | empty, furniture, paper, paper-gb, german, title, placeholders, platzhalter (`text_steps.py:209-241`) |
| Plugin limits | 60 s per `find` per document, 30 s per load, 5 s for GC cleanup | `PLUGIN_TIMEOUT`, `PLUGIN_LOAD_TIMEOUT`, `PLUGIN_COLLECT_TIMEOUT` (`plugins.py:71-77`) |
| Utterance limits | `DEFAULT_MAX_CHARS = 400`, `MIN_PIECE = 40`, `_LONGEST_READING = 64` | `utterances.py:96, 614, 761` |
| Commits touching `textprep/` | 136 | `git log --oneline \| wc -l`. The first is the project setup of 2026-11-10; the interface, registry and runner landed on 2026-11-13 (#83) |

## Design decisions and their reasons

- **D-57.** Every text rule is a step behind one interface (`TextStep`: id, languages, stage, category, `find`). Steps propose marked edits and never rewrite silently, so read-along, "what changed", the switches and the report keep working. Colin approved it on 10 Nov (`governance/kb/decision-log.md:906`). D-109 defines its "stage" field and D-112 defines `ctx`. "Nothing is summarised" is stated in `PRODUCT.md:38`.
- **D-61** (core data model). The choices that matter here:
  - (1) a span stays inside one block;
  - (2) edits may not overlap, not even two at one position;
  - (3) an `ask` edit reads the original until the user decides; the run never stops to ask; an answered ask becomes `replace` or `remove`;
  - (4) an empty span marks a position: `pause` needs one, and `replace` on one inserts text;
  - (6) `apply_edits` returns `ScriptPiece`s, not a string, so audio maps back to the source.
- **D-105** (Q15). There is one fixed registry, ordered coarse to fine, and the earlier step wins an overlap.
  - Rejected: a priority number per edit ("more to get wrong").
  - Rejected: any order with "earlier wins" ("a URL edit inside a reference block would set aside the removal of the whole block").
  - The same entry says no built-in v1.0 step may propose `ask`, because nothing answers it yet (the editable script, UC-04).
  - Refined by D-109 (stages), D-128 (a block edit claims its whole block, ends included) and D-150.
- **D-150.** `unicode-clean-up` and `line-end-hyphens` run last among the inline steps. A one-character fix placed early would set aside a later rule that covers the same text.
- **D-111.** A step that fails, or returns invalid edits, has all its edits dropped and a problem recorded. The run never stops. Tests run strict.
- **D-98.** Textprep owns the utterance cutter. Line breaks become spaces in the cutter, not edits, while a hyphen at a line end is an edit. Kokoro's input-length limit drives the fallback cuts.
- **D-151.** Odd Unicode spaces get no edits, because the cutter already reads every run of white space as one space. Invisible non-space characters are removed by edits.
- **D-157 / D-116.** `Utterance.continues` marks the parts of a sentence cut for length, and those parts get no pause.
- **D-558 / #213.** `EditKind.MOVE` plus `Stage.MOVE` read a footnote after the sentence that holds its mark. Chapters follow `read_at`. `TEXT_STEP_API` stays 1.
- **D-595.** `StepContext.switched_off` was added with a default, so `TEXT_STEP_API` stays 1.
- **D-836 / #216.** The plugin interface:
  - the public surface is `api.py`;
  - the entry-point name must equal the step id;
  - plugins run after the built-in steps of their stage, sorted by id, so they never override a built-in rule;
  - a plugin must declare `api_version` itself;
  - a plugin gets a copy of the document and is abandoned after 60 s.
- **D-710.** An edit inside a placeholder must be idempotent on its own output. The check is drawn by behaviour; there is no list of exempt steps.
- **#854 / #913.** Inline code is read as printed. Edits that touch it are dropped, except a layout hyphen join.
- **#1515 / #1516** (`docs/decisions/2026-12-02-1516.md`). Unread spans follow the job's switches, while readings assume the default switches. The exception: where a step today takes an unread span whatever the switches say, its row in the table marks it `regardless`.
- **D-55 / D-145 / D-545.** Notices replace formulas, tables, figures and (D-545) code blocks. Their wording lives only in `wording.py`.
- **#487 / D-726.** When a notice's category is switched off, a table or figure is read like a paragraph, while a formula or code block is read exactly as printed.

## Diagram ideas

1. **The main pipeline (left to right).**
   - Nodes: `Document` → `check_registry` → step loop [`handles?` → `find()` → `_proposed` validation → inline-code filter → settle] → `StepRun` → `apply_edits` → `ScriptPiece[]` → per-chapter filter (`read_at`) → `cut_utterances` → `Utterance[]` → `AudioChunk` (app).
   - Side arrows:
     - a failure goes to `StepProblem`;
     - a wrong language goes to `not_run`;
     - settle branches three ways: SWITCHED_OFF, SET_ASIDE + `won_by`, ACCEPTED;
     - `StepRun.outcomes` also feeds the report.
2. **Step order in three swimlanes**, plus a plugin slot (sorted by id) at the end of each lane.
   - BLOCK: `page-furniture` → `reference-list` → `formula-notices` → `table-figure-notices` → `code-notices` → `footnote-texts`
   - INLINE: `hidden-runs` → `links` → `citations` → `footnotes` → `affiliation-marks` → `statistics` → `numbers` → `units` → `abbreviations` → `slashes` → `unicode-clean-up` → `line-end-hyphens`
   - MOVE: `footnote-places`
3. **Edit anatomy.** Draw the printed block `"Several studies (Smith, 2019) agree. Dr. Lee"` with brackets under its spans:
   - REMOVE at 15-29 shows nothing;
   - REPLACE at 37-40 shows "Doctor";
   - PAUSE at an empty position shows ⏸;
   - ASK shows the original kept, with a "?" badge;
   - MOVE shows a whole footnote block, arrowed to a position after a sentence end in another block.
   Under each, show the resulting `ScriptPiece`.
4. **The plugin guard.**
   - Loading: entry point `sci2audio.text_steps` → `_load` (worker thread, 30 s) → `_made` checks → `_GuardedStep`. The checks, in order:
     1. callable;
     2. gives a `TextStep`;
     3. declares `api_version`;
     4. `step_problems`;
     5. plain copies;
     6. name equals id;
     7. id not built-in.
     Duplicate ids drop both plugins.
   - At run time: `find` → worker (60 s) on a `deepcopy` of the document and context → compare for mutation → `_plain_edits` rebuild → GC cleanup (5 s) → back to the runner.
   - Any failure arrow leads to `PluginProblem` (at load) or `StepProblem` (at run).

## Surprising or easy-to-misunderstand things

- **Steps never see each other's output.** Every step reads the original printed text. To read the same text the same way on a second run, it must ask `readings.py` what other steps would say or remove. That is why `readings.py` is 1,105 lines.
- **A block claims everything in it.** An accepted block-stage edit sets aside even zero-width pauses at the block's start or end (`runner.py:331-337`; test at `test_textprep_runner.py:88`; D-128).
- **Switched-off steps still run.** Their edits are listed as SWITCHED_OFF and block nothing, so the report can show what a switch would change without a second run.
- **"Footnote texts" works the other way round.** The category is off by default. Switching it on *removes* all footnotes (`steps.py:31`).
- **Built-in steps never use `ask`.** The conformance test forbids it (`allow_ask=False`, `test_textprep_conformance.py:38`). Everything else supports it:
  - the runner accepts an ask (`runner.py:9-10`);
  - `apply_edits` reads the original (`core/edits.py:206`);
  - the report says "read as printed until you decide" (`app/report.py:524`);
  - the web check page shows the same words (`web/pages.py:680-681`, string `said_ask` in `web/strings/en.toml:157`).
  No code answers an ask yet. D-61 (3) says an answered ask becomes `replace` or `remove`, and that waits for UC-04. An ask reaches the user only as a report or check-page line; the pipeline never pauses.
- **There are five edit kinds, not four.** `MOVE` was added later (#213, D-558). The glossary (`GLOSSARY.md:48`) and `PRODUCT.md:38` still list four.
- **Steps before the characters step must match printed forms.** The characters step runs late, so earlier rules see raw ligatures, maths letters and TeX accents and must match them themselves (`registry.py:14-17`).
- **Inline-code edits leave no trace.** Edits that touch inline code are dropped silently and are not in the report. This is deliberate (`runner.py:26-27`).
- **The registry docstring is slightly out of date.** Its "planned order for v1.0" mentions neither the `code-notices` block step (D-545) nor the `slashes` step (#653). `slashes` now sits just before `unicode-clean-up`.
- **Plugins can never override a built-in rule.**
  - A plugin cannot take a built-in id.
  - Two plugins with the same id are both left out.
  - The `api_version` that `TextStep` provides by default does not count; the plugin must declare it in its own class (`_declares_version`, `plugins.py:526`).
  - A timed-out plugin thread cannot be killed; it keeps running and its result is thrown away.
- **Network use is checked only in tests.** It is not blocked during a real job (`docs/plugins.md:149`). Only the conformance suite's `no_network()` checks it.
- **Plain line breaks are never edits.** The cutter folds them into spaces (`spoken_text`). Only at a hyphen at a line end does a step edit them:
  - keeping the hyphen removes the line break;
  - joining the word removes the hyphen and the line break.
- **The cutter knows its limits.** "in the U.S. Researchers found" stays one utterance (`utterances.py:15-19`). Nothing is lost; only the pause and the change in pitch are.
- **Placeholders have a fallback.** When a notice's category is switched off, tables and figures are read as prose, while formulas and code are read exactly as printed (`placeholders.py:176-191`, #487, D-726).

## Corrections made

- **Missing step list added.** The task asked for every built-in step in order, one line each. Added the ordered list of all 19 steps with id, class, category and a one-line summary, verified against `registry.py:54-78`, each class's `id`/`stage`/`category`, and its docstring.
- **Utterance `continues`.** It was attributed only to D-116. D-157 introduced the field; D-116 is the pause rule. Both are now cited.
- **Edit kinds in other documents.** The brief said "the glossary and D-57 still list four". The D-57 log entry lists no edit kinds. Replaced with `GLOSSARY.md:48` and `PRODUCT.md:38`, which do.
- **Registry docstring.** Its planned order also omits `code-notices`, not only `slashes`. Added.
- **Line breaks.** "Only a hyphen at a line end is an edit" was imprecise. The hyphen step removes the line break (keep) or the hyphen plus line break (join). Reworded.
- **Edit shape rules.**
  - Added the PAUSE "no replacement" rule and the "only MOVE has `to`" rule.
  - Added that a move must cover its whole block and that a block moves at most once (enforced in `check_edits`, not `__post_init__`).
  - Noted that ASK has no shape rule of its own.
- **`check_registry`.** The rule is now stated precisely: no step after a step of a later stage.
- **Context language.** The app passes `document.language`. Added `JobRunner.steps_for` dropping plugins when `settings.plugins` is false (#667).
- **Runner checks.** The SWITCHED_OFF check comes before the overlap check. Moves are settled by `_blocking_move`. The inline-code filter applies only to inline steps. Plugin load problems are added to `problems`.
- **`StepRun`.** Added the `document` field, defaults, `read_at` and `moved`. Added `LoadedPlugins` and `OverlappingEditsError`.
- **Plugin guard.** Plugins in a stage are sorted by id. Load failures become `PluginProblem`s. Duplicate ids drop both.
- **Conformance suite.** It runs only on the sample documents in the step's languages, and it also checks determinism and idempotence.
- **Line references fixed.**
  - utterances test `:536-550` → `:535-550`;
  - sentence-rule test `:85-91` → `:83`/`:85`;
  - placeholders test `:68-74` → `:65-76`;
  - conformance `allow_ask` `:37` → `:38`;
  - `docs/plugins.md:113-116` → `:114-115`;
  - cutter abbreviations `100-137` → `99-164`, and noted that the DE list is built from the TOML lists;
  - GLOSSARY range → `51-62`;
  - Utterance → `204-216`.
- **Web ask string.** It lives in `web/strings/en.toml:157`; `pages.py:680-681` selects it. Added.
- **Commit history.** The first commit touching `textprep/` (2026-11-10) is the project setup. The interface itself landed on 2026-11-13 (#83). Clarified.
- **Additions.**
  - D-128 for the block claim; D-61 (4); D-157.
  - #487/D-726 for the placeholder fallback.
  - The `regardless` exception in #1516.
  - `read_in_place` (#1117).
  - The "A table is skipped." example and the unnamed-figure alt-text notice.
  - D-836's api_version and copy rules.
  - Step counts per stage (6/12/1).
- **Verified unchanged.** All file line counts; the 19-step order; the 12 categories; the 5 kinds; the data-entry counts (37/79/93/76); the regression counts (403/324); the test counts (41 files, 22,383 lines, 992, 34); the 8 samples; the 60/30/5 s limits; 400/40/64; 136 commits; all quoted examples and reason strings; the D-57/D-61/D-105/D-150/D-111/D-98/D-151/D-558/D-595/D-836/D-710 contents; and `docs/decisions/2026-12-02-1516.md`.
