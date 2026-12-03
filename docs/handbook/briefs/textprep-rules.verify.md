## One-paragraph summary

The reading rules are a group of text steps in `src/sci2audio/textprep/`. They find the parts of a scientific text that a voice reads badly or that add nothing when heard: statistics, numbers, units, abbreviations, slashes, citations, links, footnote marks and the reference list. Each rule proposes an **edit**, almost always `remove` or `replace`, with a reason that quotes what was printed. The exception is `FootnotePlaceStep`, which proposes `move` edits. No rule changes the text itself (D-57, as `CLAUDE.md` cites it).

English and German have their own rules: `numbers_de.py`, `statistics_de.py` and the `data/de/*.toml` tables. The readings are pinned by 403 English and 324 German **regression cases** (`tests/regression/english.toml` and `german.toml`). Two other test sets sit beside them:
- the hand-checked line-end hyphen readings (`tests/regression/line-end-hyphens-*.toml`);
- the sentence sets in `tests/sentences/`, which pin where sentences start, not how they are read.

Every regression case must also pass a **second run**: the steps run again over their own output and must change nothing more (D-577). Three cases are known exceptions, listed as strict xfails. `scripts/second_run.py` lets you try a second run on any sentence.

## Why it exists (the problem it solves, in the user's terms)

A voice reads printed characters, not meaning. The module docstrings list the failures:
- The English front end says nothing for "<" and ">", drops the 34 of "t(34)", says "R two" for "R2", and reads "OR" as the word "or" (`statistics.py:5-7`).
- It spells units: "mg/kg" comes out as "M G slash K G", and "~" as "tilde" (`units.py:3-5`).
- misaki reads every bare four-digit number as a year (`numbers.py:13`) and drops trailing zeros (`numbers.py:22`).
- A link is spelled "h t t p s colon slash slash ...", "which buries the sentence" (`links.py:4-5`).
- The German front end loses the decimal comma ("2,5" becomes "zwei fünf") and reads the years 1100 to 1999 as counts. It says nothing for ranges, ordinals, fractions, ratios and powers, and it breaks "1.234" (`numbers_de.py:5-8`).

Citations, links and the reference list interrupt listening. The rules remove them, or read them briefly where the sentence needs them. Without these rules, nobody could follow an audiobook of a results section.

## How it works, step by step

1. **Order.** `BUILT_IN_STEPS` in `src/sci2audio/textprep/registry.py:54-78` fixes the order.
   - Block steps run first: `FurnitureStep`, `ReferenceListStep`, `FormulaNoticeStep`, `TableFigureNoticeStep`, `CodeNoticeStep`, `FootnoteTextStep`.
   - The inline steps follow: `HiddenRunStep`, `LinkStep`, `CitationStep`, `FootnoteStep`, `AffiliationMarkStep`, `StatisticsStep`, `NumbersStep`, `UnitStep`, `AbbreviationStep`, `SlashStep`, `UnicodeStep`, `LineEndHyphenStep`.
   - The move step `FootnotePlaceStep` runs last.
   - Where two edits overlap, the earlier step wins (registry docstring and `runner.py:1`, Q15).
   - Statistics comes before numbers (D-190). The slash step comes after every step that reads a slash of its own (#653).
   - The characters and hyphenation steps run last, so a one-character fix does not block the rules before them. Those rules therefore see the printed characters, such as ligatures and maths letters (D-150).
2. **Each step reads the printed text, not another step's output** (D-57; `readings.py:3-4`). For example, `NumbersStep.find` (`numbers.py:342-375`) takes each block view from `second_run(self.id, document, context).blocks()` (`readings.py:669`). That view is the text without the **unread spans** that other steps remove, so the step sees what a second run would see.
3. **Rules propose candidates.**
   - Each rule returns `Candidate(start, end, replacement, reason)` (`notation.py:33-39`).
   - `pick()` (`notation.py:42`) keeps candidates in rule order and drops any that overlaps one already kept.
   - `to_edits()` (`notation.py:158`) turns them into `core.Edit` objects.
4. **Language split.**
   - `NumbersStep` calls `find_numbers_de` for German and `find_numbers` otherwise (`numbers.py:345-346`).
   - `StatisticsStep` has `_german` and `_english` (`statistics.py:300` and `319`). `_german` combines `find_statistics_de` (`statistics_de.py:153`) with the shared operator rule, using `OPERATORS_DE`.
   - Units and abbreviations come from tables: `data/en/` and `data/de/` each hold `units.toml` and `abbreviations.toml`.
   - The Roman-numeral keywords are their own lists: `_KEYWORDS` in `numbers.py:300` and in `numbers_de.py:1620`.
5. **Steps share readings.** Sometimes a rule must know what another step will say, for example that the units step reads "x" as "times". It then asks `readings_of(step, text, language)` or `words_of(step, language)` in `readings.py` (#1107).
6. **The runner.** `run_steps` (`runner.py:137`) settles the overlapping edits. It returns a `StepRun` whose `outcomes` each hold an `edit`, `category`, `status` and `won_by`. `StepRun.script()` gives the listening script as `ScriptPiece`s.
7. **Checks.**
   - `tests/unit/test_textprep_regression.py:59` compares each English case's script, and its `utterances` where given, with `expected`.
   - The test at `:225` runs the steps a second time (`read_twice`) and asserts that nothing changes.
   - The test at `:250` checks that the utterances are cut the same on both runs (#482).
   - `tests/unit/test_textprep_regression_german.py` does the same for `german.toml`.

## Key concepts

- **Text step / Edit.** A text step is one rule set that proposes edits.
  - An edit is `remove`, `replace`, `pause`, `ask` or `move`, and always carries a reason and a step id (`core/edits.py:40-72`; GLOSSARY.md:43-49 lists the first four).
  - No built-in v1.0 step proposes `ask` (registry docstring).
  - Reasons quote the printed form, for example `range "3–5" read with "to"` (`notation.range_reason`, `notation.py:332-338`; D-175 for citations and links).
- **Reading.** What the built-in steps say for a span of printed text in one language (GLOSSARY.md:51-52). It is offered through `readings.py`, so a step's own edits and what other steps expect of it come from the same function and cannot drift apart.
- **Unread span.** Printed text that a step removes, such as a link or a citation, so a second run no longer sees it (GLOSSARY.md:55-56). Unread spans follow the job's switches, while readings assume the defaults (`docs/decisions/2026-12-02-1516.md`).
- **Second run.** The steps run again over the listening script as if it were printed. A reading is stable when the second run speaks the same words (GLOSSARY.md:59-60, D-577).
  - This explains much of the code's complexity. For example, "2019 kg" must read the same before and after it has become "2,019 kilograms" (`docs/decisions/2026-11-29-563.md`).
- **Edition signal** (D-812). A bracket such as "(1988/2019)" shows that the document cites two editions. Only then is "(153/150)" a page reference (`citations.py:edition_signal`, line 403; `edition_readings`, line 478).
  - With citations on (the default), it is removed like a citation.
  - It is read "(page 153, or 150)" only where citations are read, that is with the Citations category switched off (rule E1 in `numbers.py`).
- **Label words.** Words such as "Figure", "Table" and "Kapitel" make the next number a label, so no unit is read after it ("Figure 2 A") (`units.toml [words] labels`).
- **Roman-numeral keywords.** Roman numerals are read as numbers only after a keyword ("War", "Phase", "Type", "Chapter", "Figure" ...; German "Kapitel", "Teil", "Weltkrieg" ...). The keywords are listed in `_KEYWORDS` (`numbers.py:300`, `numbers_de.py:1620`) and turned into candidates by `notation.roman_candidates`.
- **Fold.** `notation.fold` (`notation.py:203`) maps maths letters such as "𝑝" to plain "p" without changing the text's length, so the "p < .05" rule also finds "𝑝 < .05".
- **Superscript citations.** In a document whose reference list is numbered 1, 2, 3 … without a gap, a superscript number that names an entry is a citation, not a footnote mark (Nature style, #100). See `footnotes.superscript_citations` (`footnotes.py:241`) and `references.numbered_entries`.

## Module map

| Path | Lines | Role |
|---|---|---|
| src/sci2audio/textprep/numbers.py | 974 | `NumbersStep`, English rules N1–N10, R1, E1 |
| src/sci2audio/textprep/numbers_de.py | 1924 | German rules N-de-1 to N-de-10 (`find_numbers_de`), plus `dash_run_read` and `tildes_read_after`, which both languages use |
| src/sci2audio/textprep/citations.py | 3295 | `CitationStep`: numeric, alphanumeric-key, author-year and narrative citations, identifier brackets, edition page pairs |
| src/sci2audio/textprep/units.py | 1062 | `UnitStep`: units after numbers, degrees, magnitudes (K/M/B), ≈ ~ × x µ |
| src/sci2audio/textprep/statistics.py | 882 | `StatisticsStep` S1–S6: operators, df, squared statistics, CI, OR, logic arrows |
| src/sci2audio/textprep/statistics_de.py | 273 | German S-de-1 to S-de-6 (`find_statistics_de`) |
| src/sci2audio/textprep/links.py | 1320 | `LinkStep`: removes URLs, DOIs, arXiv ids and e-mail addresses, and repairs the sentence around them |
| src/sci2audio/textprep/footnotes.py | 1365 | `FootnoteStep`, `FootnoteTextStep`, `AffiliationMarkStep`, `FootnotePlaceStep`, `superscript_citations`, `raised_numbers`, `raised_exponents` |
| src/sci2audio/textprep/references.py | 275 | `ReferenceListStep`: leaves the reference list out, with or without a heading (D-146, D-646) |
| src/sci2audio/textprep/notation.py | 510 | Shared helpers: `Candidate`, `pick`, `to_edits`, `fold`, Roman numerals, ranges, ratios, `squared`, `odds_ratios` |
| src/sci2audio/textprep/abbreviations.py | 361 | `AbbreviationStep`, driven by `data/<lang>/abbreviations.toml` |
| src/sci2audio/textprep/slashes.py | 265 | `SlashStep`: a slash between words read "and"/"und" or "or"/"oder" |
| src/sci2audio/textprep/readings.py | 1105 | What each step reads; the second-run views (`second_run`, `BlockView`) |
| src/sci2audio/textprep/registry.py | 112 | `BUILT_IN_STEPS` order, `check_registry` |
| src/sci2audio/testing/regression.py | 278 | Case format, `run_case`, `second_run`, `read_twice`, `cut_twice` |
| scripts/second_run.py | 49 | Command-line tool that compares a text's first and second run |
| tests/regression/english.toml / german.toml | 5989 / 5301 | 403 / 324 cases |
| tests/regression/line-end-hyphens-en.toml / -de.toml | 593 / 54 | Not in the case format: en has 7 `[[paper]]` and 7 `[[miss]]` tables, de has 1 `[[paper]]`. They hold every line-end hyphen in the corpus papers with its hand-checked reading (join/keep/none), read by `tests/unit/test_textprep_hyphens.py` |
| tests/sentences/*.txt | 968 total | Hand-checked sentence starts for the sentence-boundary metric (D-715, D-719), read by `tests/unit/test_sentence_boundaries.py` |

## Data shapes

- **`core.Edit`** (`core/edits.py:47-56`): `span`, `kind`, `reason`, `step`, `replacement=""`, `to=None`.
  - A `replace` edit needs a replacement.
  - A `remove` edit needs a non-empty span and no replacement.
  - Only a `move` edit has a `to`.
- **`notation.Candidate`**: `start`, `end`, `replacement`, `reason`.
- **Regression case (TOML)** (`testing/regression.py:3-33`):
  - Required: `id` (kebab-case), `audit` (row of the English audit, or 0), `issue`, `goal`, `blocks`, `expected`.
  - Optional: `language`, `sections`, `switched_off`, `utterances`.
  - A block may give `runs = ["The effect was small.", { sup = "1" }, " It held."]` in place of `text`. A run may also be `{ text = …, tags = [...] }`. A block may also give `page` and `pictures`.
  - Field use in english.toml: `utterances` 34, `sections` 21, `switched_off` 11, `language` 6.
  - Field use in german.toml: `language` 324, `utterances` 36, `sections` 13, `switched_off` 4.
- **Unit entry** (`data/en/units.toml` header): `printed`, `singular`, `plural`, `length`, `per_only`, `not_before_word`, `region`.
  - German entries also carry `gender`, and one carries `square_after_per`.
  - The English `[[magnitude]]` entries use `reads`.
  - The English `[words]` table holds per, square, cubic, squared, cubed, approximately, about, times, `labels` and `articles`. The German one adds decimal, joined_powers, hyphen_singular, dative, accusative, label_joins and one, and has no articles.
- **Abbreviation entry** (`data/<lang>/abbreviations.toml`):
  - English entries use `printed`, `reads`, `before` and sometimes `can_end_sentence`.
  - `before` is one of `anything`, `number`, `label`, `word`, `date` or `law`; `date` and `law` occur only in German (#264).
  - German entries may add `exact_case`, `before_year`, `inside_citation`, `after_page`, `after_paragraph` and `after_sentence`.
- **Sentence set** (`tests/sentences/README.md`): one sentence per line.
  - `~ ` marks a start that counts either way, `---` marks a gap, `# ...` is a comment and `@page N` marks a page.
  - `known-errors.toml` holds `[[error]]` entries (`file`, `kind` FP/FN, `at`, `class`, `issue`, `why`).
  - `[floors.en]` and `[floors.de]` hold precision and recall, all 1.000 now.

## Concrete examples (quoted exactly from tests/regression/*.toml unless noted)

**Statistics**
1. `statistics`: "…(p < .05, 95% CI [1.2, 3.4])." → "…(p less than .05, 95% confidence interval 1.2 to 3.4)."
2. `df-parentheses`: "t(34) = 2.45, p = .021, and F(2, 57) = 4.31" → "t of 34 equals 2.45, p equals .021, and F of 2 and 57 equals 4.31"
3. `squared-statistics`: "R2 = .45 … (η² = .06), χ2(1, N = 120) = 5.6." → "R squared equals .45 … (eta squared equals .06), chi-square of 1, N equals 120 equals 5.6."
4. `odds-ratio`: "(OR = 1.5, 95% CI [1.1, 2.0])" → "(odds ratio equals 1.5, 95% confidence interval 1.1 to 2 point 0)"
5. `symbols`: "(± 12%) … ≥ 18 years" → "(plus or minus 12%) … greater than or equal to 18 years"
6. German `de-statistics-test-statistics`: "t(34) = 2,45, p < .05, d = 0,42." → "t mit 34 Freiheitsgraden gleich 2 Komma 4 5, p kleiner als 0 Komma 0 5, d gleich 0 Komma 4 2."
7. German `de-statistics-f-chi-squared-effect-sizes`: "χ²(1) = 3,9; … ηp² = .08." → "Chi-Quadrat mit 1 Freiheitsgrad gleich 3 Komma 9; … partielles Eta-Quadrat gleich 0 Komma 0 8."
8. German `de-statistics-confidence-interval-after-percent`: "Das 95 %-KI [1,2; 3,4]" → "Das 95 Prozent Konfidenzintervall 1 Komma 2 bis 3 Komma 4"

**Numbers**

9. `minus-sign`: "Scores fell from −0.5 to −3 (r = −.32)." → "Scores fell from minus 0.5 to minus 3 (r equals minus .32)."
10. `number-ranges`: "3–5 and 18-25 years, … from 2010–2015, in lines 4 – 9." → "3 to 5 and 18 to 25 years, … from 2010 to 2015, in lines 4 to 9."
11. `hyphens-that-are-not-ranges`: "The team won 3-1 against COVID-19 on 2021-03-12." → "The team won 3-1 against COVID-19 on 12 March 2021."
12. `four-digit-count`: "We enrolled 1234 participants and n = 1999 controls." → "We enrolled 1,234 participants and n equals 1,999 controls."
13. `four-digit-years`: "In 2019 studies used the 2019 guidelines; … GTX 1080 Ti." → unchanged.
14. `trailing-zeros`: "The mean was 2.50 and the slope 1.00, compared with .050 before." → "The mean was 2 point 5 0 and the slope 1 point 0 0, compared with .050 before."
15. `powers`: "3 × 10−4 and 10^-2; the variance σ² stayed." → "3 times 10 to the power of minus 4 and 10 to the power of minus 2; the variance σ squared stayed."
16. `ratios-and-fractions`: "A 3:1 mix at 10:30 cut it to 1/10 the size, and 17/20 passed." → "A 3 to 1 mix at 10:30 cut it to 1 tenth the size, and 17 out of 20 passed."
17. `grouped-digits`: "About 50\u2009000 cells and 1 000 000 reads." → "About 50,000 cells and 1,000,000 reads."
18. `roman-numerals`: "During World War II and in Phase III trials" → "During World War 2 and in Phase 3 trials"
19. `slash-dates-en-us` and `slash-dates-en-gb`: "03/12/2019" → "March 12, 2019" (en-US) or "3 December 2019" (en-GB). "03/12/19" and "13/13/2019" stay as printed.
20. German `de-numbers-decimals`: "2,45 und 0,5; r = .45" → "2 Komma 4 5 und 0 Komma 5; r gleich 0 Komma 4 5"
21. German `de-numbers-thousands-and-years`: "1.234 Personen im Jahr 1998, in den 1990er Jahren" → "1234 Personen im Jahr 19 hundert 98, in den 19 hundert 90er Jahren"
22. German `de-numbers-ordinals-and-dates`: "Am 3. Mai 1998, am 12.03.2019 und vom 3. bis 5. Mai lief die 2. Welle" → "Am dritten Mai 19 hundert 98, am zwölften März 2019 und vom dritten bis fünften Mai lief die zweite Welle"
23. German `de-numbers-fractions-ratios-times`: "Etwa 1/2 und 2/3 …, 17/20 Punkte … 3:1, um 13:30 Uhr." → "Etwa ein halb und 2 Drittel …, 17 von 20 Punkte … 3 zu 1, um 13 Uhr 30."

**Units and symbols**

24. `units`: "Doses of 3.5 mg/kg were given at 37 °C." → "Doses of 3.5 milligrams per kilogram were given at 37 degrees Celsius."
25. `units-per`: "2 m s⁻¹ … 3 J/(kg·K)." → "2 metres per second … 3 joules per kilogram per kelvin."
26. `units-magnitudes`: "441K apps, 332M words, 100k steps and a 175B model." → "441 thousand apps, 332 million words, 100 thousand steps and a 175 billion model."
27. German `de-units-symbols`: "3x so schnell, 2 × 3 Felder, ≈ 5 Minuten und ~10 Proben." → "3 mal so schnell, 2 mal 3 Felder, ungefähr 5 Minuten und etwa 10 Proben."

**Citations**

28. `author-year-citations`: "…young children (Smith et al., 2019; Jones & Lee, 2020)." → "…young children."
29. `numeric-citations`: "However, findings remain inconsistent [2–6, 16, 17]." → "However, findings remain inconsistent."
30. `numeric-citation-refs`: "the blueprint of Refs. [53, 58]" → "the blueprint of references 53 and 58"
31. `author-year-mixed-bracket`: "(RNNGs; Dyer et al., 2016; Kim et al., 2019)" → "(RNNGs)"
32. `narrative-citation`: "As shown by Smith (2019), the effect holds." → "As shown by Smith, the effect holds."
33. German `de-citations-numeric`: "Siehe auch [2–6]." → "Siehe auch Quellen 2 bis 6."
34. `citations-page-pairs-after-an-edition-signal-read`, a case with `switched_off = ["citations"]`: "(153/150)" → "(page 153, or 150)".
    - This happens only because the same text has "Ruthard (1988/2019)", the edition signal.
    - With citations on, the pair is removed like a citation.

**Links**

35. `url-and-e-mail`: "Data are available at https://doi.org/10.1007/s10578-016-0626-7 and www.example.org/data. Contact: j.doe@uni-example.edu." → "Data are available."
36. `doi-forms`: "…listed as doi:10.1000/xyz123. … archived (DOI: 10.1038/s41565-023-01470-8)." → "…listed. … archived."
37. German `de-links-preposition-before-a-link`: "Die Daten sind unter https://x.org/d verfügbar." → "Die Daten sind verfügbar."

**Footnotes**

38. `footnote-with-superscript-mark`: runs `['The effect was small.', {sup='1'}, ' It held in both groups.']` plus a note "1 Measured with the short form."
    - Result, three lines: "The effect was small." / "Footnote 1. Measured with the short form." / "It held in both groups."
    - The note is moved after its sentence (#213).
    - In German (`de-footnote-with-superscript-mark`) the note is introduced with "Fußnote 1." (#212).

**Abbreviations**

39. `abbreviations-latin`: "E.g., the first model, i.e. the baseline, did worse; cf. the second, viz. the large one." → "For example, the first model, that is the baseline, did worse; compare the second, namely the large one."
40. `abbreviations-labels`: "Eq. (8) and eq.(1), see Figs. 2 and 3, … Sec. III, … App.B." → "Equation (8) and equation (1), see Figures 2 and 3, … Section 3, … Appendix B."
41. German `de-abbreviations-u-a-before-a-year`: "Laut Müller u. a. (2019) gilt das u. a. in Berlin." → "Laut Müller und andere gilt das unter anderem in Berlin."

**Logic arrows**

42. `implication-arrows-between-operands`: "If A ⇒ B and B ⇐ C, then A ⇔ C" → "If A implies B and B is implied by C, then A if and only if C"

**Slashes**

43. `a-slash-between-words-reads-and`: "We mean schools/clubs/centres." → "We mean schools, clubs and centres."; "yes/no" → "yes or no".
44. German `de-a-slash-between-words-reads-und`: "Die Sozial-/Kulturpädagogik am Ein-/Ausgang" → "Die Sozial- und Kulturpädagogik am Ein- und Ausgang".
45. These stay as printed:
    - "120 words/min" and "3 dollars/user" (`a-rate-after-a-slash-stays`);
    - "Die Lehrer/Innen und Mitarbeiter/In." (`de-gender-forms-with-a-capital-or-a-double-suffix-stay`).

## Numbers

All counts were made with light commands only (`wc -l`, `grep -c` and a `tomllib` read).
- **12 rule modules: 12,506 lines** (`wc -l`). The biggest is `citations.py` (3,295), then `numbers_de.py` (1,924).
- **Regression cases:** 727 in all, 403 in english.toml and 324 in german.toml (`grep -c '^\[\['` and `len(tomllib…['case'])`).
  - The line-end hyphen files are another format: en has 7 papers and 7 listed misses, de has 1 paper.
  - Issues with the most English cases: #66 (citations and links, 43), #68 (units and abbreviations, 29), #67 (numbers and statistics, 20).
  - German: #113 (units and abbreviations, 30), #130 (numbers and statistics, 16).
- **Second-run exceptions** (strict xfail, so a fix makes the test fail until the entry is removed):
  - English: 2 cases in `SECOND_RUN_EXCEPTIONS` and 4 in `SECOND_RUN_CUT_EXCEPTIONS` (`tests/unit/test_textprep_regression.py:26-54`).
  - German: 1 and 2 (`tests/unit/test_textprep_regression_german.py:27-45`).
- **Unit table:** 169 `[[unit]]` entries (en 93, de 76) and 3 `[[magnitude]]` entries, all in English (`grep -c '^\[\['` gives en 96, de 76).
- **Abbreviation table:** 37 English and 79 German entries (`grep -c '^\[\['`).
- **Sentence sets:** 9 text files, 968 lines. `known-errors.toml` lists 4 errors, all in the stress sets and all "kept on purpose". Both floors are 1.000.
- **Decision files:** 82 in `docs/decisions/` (`ls | wc -l`), each a single line. The archive `docs/decisions.md` has 43 lines.
  - 48 files mention "decided by Claude", "decided by the agent", "lead session" or "coordinator". 31 say "ruled by Colin". A file can be in both groups (grep counts).
- **Commits per module** (`git log --oneline | wc -l`): citations 45, numbers 36, numbers_de 36, units 37, statistics 30, notation 21, footnotes 17, links 17, abbreviations 16, statistics_de 10, references 5, slashes 4.
- **Test functions** (`grep -c 'def test_'`):
  - citations: `test_textprep_citations.py` 88, `_citations_links_corpus` 5, `_links_citations_de` 24, so 117 (121 with `_citation_guess`);
  - `units_abbreviations` and `units_per_and_german_readings`: 85;
  - statistics (`statistics` and `numbers_statistics_de`): 62;
  - numbers (`numbers`, `numbers_before_a_sign`, `numbers_statistics_de`): 59;
  - `test_textprep_slashes.py`: 8. Two of them are parametrized: 28 printed → said pairs that are read, and 42 that are left as printed.

## Design decisions and their reasons

- **D-57, faithful text.** The archive entry is titled "Text preparation as plugins", and `CLAUDE.md` cites D-57 for faithful text. Steps propose marked edits, never silent rewrites. Each step reads the printed text, which is why `readings.py` exists (#1107).
- **D-54, D-176.** Ordinary numbers stay digits, because the voice front end (misaki) reads them well. Rules act only where it fails (`numbers.py:5-8`).
- **D-577, second run.** Output must be stable when the steps run again over it, and every regression case checks this.
  - The archive entry for D-577 (`governance/kb/decision-log.md`, which is in the repo and named in `docs/decisions.md:2`) is "The textprep v1.2 batch plan: three PRs", the plan to fix the English second-run reading issues.
  - The code and the glossary use D-577 as the name of the second-run guarantee.
- **D-150.** The characters and hyphenation steps run last, so the rules before them see printed forms such as ligatures and maths letters.
- **D-190.** Statistics runs before numbers.
- **Citations and links:**
  - D-171 to D-173 (what a citation is; removed as an aside, read where the sentence needs it);
  - D-175 (every citation and link edit names what it removes as printed);
  - D-167 to D-170 (links).
- **Numbers:**
  - D-182 (four-digit counts), D-183 (ranges), D-184 (trailing zeros), D-185 (Roman numerals), D-186 (ratios and fractions), D-187 (powers), D-188 (ISO dates), D-189 (grouped digits);
  - D-478 and D-479 (German decimals and years).
- **Statistics:** D-177 to D-181 (D-178 splits the symbols between #67 and #68); D-477 (German df brackets).
- **Units:** D-236 to D-242 (D-238 is British spelling).
- **Abbreviations:** D-227 to D-235 (D-234 keeps the full stop at a sentence end; D-231 and D-232 leave "et al." and "Dr." alone).
- **Footnotes and the reference list:** D-142 and D-558 (footnote categories and placement); D-146 and D-646 (reference list, with and without a heading).
- **Newer rulings:** D-812 (edition page pairs) and D-816 (slashes).
- **Recent rulings, each a file named `docs/decisions/<date>-<issue>.md`:**
  - `2026-12-01-131.md`: the order of a slash date follows the language tag's region alone, never the voice's accent. Only US and GB order a date.
  - `2026-12-01-114.md`: en-US reads "meter", and other English tags read "metre".
  - `2026-11-28-1231.md`: any dash between two Roman numerals after a keyword is a range ("Chapter I — V" is "Chapter 1 to 5").
  - `2026-11-28-1237.md`: "words/min" is a rate and stays as printed.
  - `2026-11-28-1250.md`: German gender forms such as "Lehrer/Innen" stay as printed.
  - `2026-11-29-563.md`: "2019 kg" reads "2,019 kilograms".
  - `2026-11-29-845.md`: in a document that names a derivation, "⇒" between symbol strings reads "derives" (German "ergibt").
  - `2026-11-29-867.md`: a logic arrow reads its words between any operands, except where the text names the arrow.
  - `2026-11-29-1328.md`: a statistic read by name counts by its words for the slash rule.
  - `2026-12-02-1516.md`: unread spans follow the job's switches.
- **What a decision file looks like.** Each is one dated line.
  - It names its issue and says who decided: "ruled by Colin at triage…", or "decided by Claude under Colin's go-ahead … Colin may overrule", or "decided by the agent within the issue's scope", or "the lead session".
  - A reading ruling states the edge case precisely, often with examples in both languages, and many exist to keep the second run stable.
  - Not all 82 files are about readings. Some cover the interface (Prepare page, library), CI and merging (#1440, #1131), layout and the audio job.

## Diagram ideas

1. **Inline step pipeline.** One line of boxes in run order, each labelled with an example:
   - Hidden runs → Links ("https://…" removed) → Citations ("[12]" removed or read "reference 12") → Footnote marks → Affiliation marks → Statistics ("p < .05" → "p less than .05") → Numbers ("3–5" → "3 to 5") → Units ("mg/kg" → "milligrams per kilogram") → Abbreviations ("e.g." → "for example") → Slashes ("yes/no" → "yes or no") → Unicode → Line-end hyphens → Footnote place (move).
   - A side note: "on overlap the earlier step wins".
2. **One sentence through the rules.** Input: "The groups differed, t(34) = 2.45, p = .021 [12]." These are the edits from an actual `run_steps` run:
   - citations: remove "[12]", reason `numeric citation "[12]" is not read (TP-03)`.
   - statistics: replace "(34)" with " of 34", reason `degrees of freedom "(34)" read as "of 34"`.
   - statistics: replace each "=" with " equals ", reason `"=" read as "equals"`.
   - Output: "The groups differed, t of 34 equals 2.45, p equals .021."
3. **The second-run loop.** Document → `run_steps` → script → `rebuilt_from_script` → document′ → `run_steps` → script′.
   - A comparison diamond reads "same?": if yes, the reading is stable (D-577); if no, the test fails, unless the case is a listed strict xfail.
   - A side branch shows `scripts/second_run.py`, which prints SAME or DIFF.
4. **Language fork.** `NumbersStep.find` → is the language "de"?
   - If yes: `find_numbers_de` ("2,45" → "2 Komma 4 5").
   - If no: `find_numbers` ("2.50" → "2 point 5 0").
   - Both use `notation.py` (Roman numerals, ranges, `pick`).
   - Draw the same fork for `StatisticsStep`: `_german`, which calls `statistics_de.find_statistics_de`, and `_english`.

## Surprising or easy-to-misunderstand things

- **Many numbers are left alone on purpose.** "In 2019 studies used the 2019 guidelines; we select 1000 examples on a GTX 1080 Ti." comes out unchanged, because the voice already reads these well (D-54, D-176).
- **"1.00" becomes "1 point 0 0"**, because misaki would drop the zeros (D-184). Without a leading digit, ".050" stays as printed.
- **"et al." is not spelled out**, because misaki already reads it (abbreviations.toml header, D-231 and D-232).
- **A citation can be kept** where the sentence needs it:
  - "discussed in [26, 61, 86, 93, 128]" becomes "discussed in references 26, 61, 86, 93 and 128" (`numeric-citation-in-the-sentence`);
  - "Wie in [12] gezeigt" becomes "Wie in Quelle 12 gezeigt".
- **A page pair is removed by default.** "(153/150)" is read "(page 153, or 150)" only after an edition signal and with Citations switched off. Otherwise it goes like a citation.
- **A Roman numeral pair can stay as printed.** In `de-numbers-roman-and-labels`, "Teil II und III der Studie" becomes "Teil 2 und 3", but "dazu Teil II und III." at the sentence end stays as printed. The rule for a part keyword's numeral before a full stop is #976 (`numbers_de.py` `_PART_KEYWORDS`), and the list case is #996 (`docs/decisions.md`, 2026-11-24).
- **"10:30" stays "10:30"** as a time, while "3:1" becomes "3 to 1".
- **The slash-date format follows the language tag's region.** Plain `en` leaves "03/12/2019" as printed.
- **Rules depend on each other through readings.** For example, the slash rule reads "z. B./u. a." as "zum Beispiel und unter anderem", because it counts an abbreviation by its read words. Much of the code's size comes from keeping first and second runs equal, not from the basic readings.
- **`scripts/second_run.py`** (49 lines) runs each text as one paragraph, or as a heading with `--heading`, through `run_steps(..., strict=True)`.
  - It rebuilds the document from the script with `rebuilt_from_script` and runs the steps again.
  - It prints `SAME` with the reading, or `DIFF` with both runs, and exits with status 1 on any difference.
  - Its docstring calls it "the quick look before a regression row for a text rule (#1227)".
  - Example calls: `uv run python scripts/second_run.py en "It is 3x-2 here." "A=-3"` and `uv run python scripts/second_run.py de --heading "Kapitel IV.≈1"`.
- **Known second-run failures are tests too.** Three cases are strict xfails: two English and one German.
  - Two of them are the maths-italic-letter case in each language, `maths-italic-letter-after-a-number-is-no-unit` and its German twin ("the owner decides, #1082").
  - The third is `units-a-caret-power-after-a-true-minus` (#1363).
  - A fix makes the xfail fail, so the entry has to be removed.
- **Reasons are always in English**, even in a German job (`numbers_de.py:10`).
- **The sentence sets test sentence starts, not readings.** They feed the sentence-boundary metric (D-715, D-719), and every listed error must still happen. This works as a ratchet: a fix that removes an error must also remove its entry.

## Corrections made

- **Second-run exceptions:** the brief said 5 strict xfails and 4 cut exceptions. English has 2 and 4 (`test_textprep_regression.py:26-54`), and German has 1 and 2 (`test_textprep_regression_german.py`). I fixed the count in the Numbers section and in "Surprising things", and named the three xfail cases.
- **Line-end hyphen files:** these are not regression cases. They hold `[[paper]]` and `[[miss]]` tables (en 7+7, de 1) with hand-checked hyphen readings, read by `test_textprep_hyphens.py`. I removed "14 / 1 cases" and the total of 742; the regression cases total 727.
- **The sentence sets** pin sentence boundaries, not readings. I reworded the summary and the module map and added a note under "Surprising things".
- **D-577 and the archive:** `governance/kb/decision-log.md` is in the repo (`git ls-files` lists it); the brief said it is not. Its D-577 entry is the "textprep v1.2 batch plan", aimed at second-run issues. The code uses D-577 as the name of the second-run guarantee. I said so.
- **Edition page pairs:** the regression case has `switched_off = ["citations"]`. With citations on, the pair is removed (rule E1: "with citations removed, its removal wins"). I added this to the key concept, example 34 and "Surprising things".
- **Roman-numeral keywords** come from `_KEYWORDS` in `numbers.py:300` and `numbers_de.py:1620`, not from `units.toml` labels. I split them out as their own concept.
- **Unit table:** the 3 `[[magnitude]]` entries are English only. I listed the full `[words]` keys for both languages and the extra German fields (`gender`, `square_after_per`).
- **Abbreviation fields:** `exact_case`, `before_year` and the `date`/`law` values occur only in the German file. I added the other German fields (`inside_citation`, `after_page`, `after_paragraph`, `after_sentence`).
- **Slash tests:** the two parametrized tests hold 28 "read" pairs and 42 "left as printed" pairs, not about 30 in all.
- **Citation test count:** I named the files behind 117 (121 with `citation_guess`).
- **Block steps:** I named the three notice steps (`FormulaNoticeStep`, `TableFigureNoticeStep`, `CodeNoticeStep`) and added D-190 (statistics before numbers).
- **Edit kinds:** the summary said rules propose only remove/replace. `FootnotePlaceStep` proposes `move` edits, and no built-in step proposes `ask`.
- **Runner output:** `run_steps` returns a `StepRun` whose outcomes hold `edit`, `category`, `status` and `won_by`; `.script()` gives the `ScriptPiece`s. I also added that `_german` calls `find_statistics_de`.
- **German checks:** added `test_textprep_regression_german.py`, which runs the same checks on `german.toml`.
- **Line references:**
  - `links.py` 4-5 (was 3-4);
  - `numbers_de.py` 5-8 (was 3-7); the reasons-in-English line is 10 (was 9);
  - `statistics.py` 5-7;
  - `registry.py` 54-78;
  - `numbers.py` 5-8 for D-54/D-176.
- **German front-end failures:** added the ordinals, fractions, ratios, powers and "1.234" that the `numbers_de.py` docstring also lists.
- **Decision files:**
  - "Most exist to keep the second run stable" was too broad: many of the 82 files are about the interface, CI, merging, layout or audio.
  - The 48 and 31 counts are files, and a file can be in both groups.
  - Added the other attribution forms ("decided by the agent", "lead session").
  - Made the 845 and 867 summaries precise: "a document that names a derivation", and "except where the text names the arrow".
- **D-57:** noted that the archive titles it "Text preparation as plugins".
- **Diagram 2:** checked it with an actual `run_steps` run and added the exact edit reasons.
- **Additions:**
  - superscript citations (Nature style, #100, `footnotes.superscript_citations`);
  - the `numeric-citation-in-the-sentence` case id and its full output;
  - the case ids for the German footnote, slash and gender-form examples;
  - German field-use counts;
  - the second `second_run.py` example from its docstring;
  - D-477 and D-646, plus the archive titles of the D-number groups.
- All 45 quoted examples were checked against the TOML and match.
- These counts were re-measured and match the brief: 12,506 lines, 403/324 cases, 37/79 abbreviation entries, 82 decision files, 968 sentence lines, commit counts, the most frequent issue numbers, and field use in english.toml.

Relevant files:
- /Users/colinmeng/Projekte/sci2audio/tests/unit/test_textprep_regression.py
- /Users/colinmeng/Projekte/sci2audio/tests/unit/test_textprep_regression_german.py
- /Users/colinmeng/Projekte/sci2audio/tests/regression/line-end-hyphens-en.toml
- /Users/colinmeng/Projekte/sci2audio/governance/kb/decision-log.md
- /Users/colinmeng/Projekte/sci2audio/src/sci2audio/textprep/numbers.py
