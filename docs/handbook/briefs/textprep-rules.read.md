## One-paragraph summary

The reading rules are a group of inline text steps in `src/sci2audio/textprep/`. They find the parts of a scientific text that a voice reads badly or that add nothing when heard: statistics, numbers, units, abbreviations, slashes, citations, links, footnote marks and the reference list. Each rule proposes an **edit** (`remove` or `replace`) with a reason that quotes what was printed. No rule changes the text itself (D-57). English and German have their own rules (`numbers_de.py`, `statistics_de.py`, `data/de/*.toml`). Three test sets pin the behaviour: 403 English and 324 German **regression cases** (`tests/regression/*.toml`), and the sentence sets in `tests/sentences/`. Every case must also pass a **second run**: the steps run again over their own output and must change nothing more (D-577). `scripts/second_run.py` lets you try that on any sentence.

## Why it exists (the problem it solves, in the user's terms)

A voice reads printed characters, not meaning. The module docstrings list the failures:
- The English front end reads "<" and ">" as nothing, drops the 34 of "t(34)", says "R two" for "R2", and reads "OR" as the word "or" (`statistics.py:3-7`).
- It spells units: "mg/kg" comes out as "M G slash K G", and "~" as "tilde" (`units.py:3-5`).
- It reads every bare four-digit number as a year (`numbers.py:13`) and drops trailing zeros (`numbers.py:22`).
- A link is spelled "h t t p s colon slash slash ..., which buries the sentence" (`links.py:3-4`).
- The German front end loses the decimal comma ("2,5" becomes "zwei fünf"), reads the years 1100 to 1999 as counts, and says nothing for ranges (`numbers_de.py:3-7`).

Citations, links and the reference list interrupt listening. The rules remove them, or read them briefly where the sentence needs them. Without these rules, an audiobook of a results section cannot be followed.

## How it works, step by step

1. **Order.** `BUILT_IN_STEPS` in `src/sci2audio/textprep/registry.py:53-78` fixes the order: block steps first (furniture, `ReferenceListStep`, the notices, `FootnoteTextStep`), then the inline steps `HiddenRunStep`, `LinkStep`, `CitationStep`, `FootnoteStep`, `AffiliationMarkStep`, `StatisticsStep`, `NumbersStep`, `UnitStep`, `AbbreviationStep`, `SlashStep`, `UnicodeStep`, `LineEndHyphenStep`, and last the move step `FootnotePlaceStep`. Where two edits overlap, the earlier step wins (registry docstring, Q15). The characters steps run last so that a one-character fix does not block the other rules (D-150).
2. **Each step reads the printed text, not another step's output** (D-57; `readings.py:3-4`). For example, `NumbersStep.find` (`numbers.py:342-375`) takes each block view from `second_run(self.id, document, context).blocks()` (`readings.py:669`). That view is the text without the **unread spans** other steps remove, so the step sees what a second run would see.
3. **Rules propose candidates.** Each rule returns `Candidate(start, end, replacement, reason)` (`notation.py:33-39`). `pick()` (`notation.py:42`) keeps candidates in rule order and drops any that overlaps one already kept. `to_edits()` turns them into `core.Edit` objects.
4. **Language split.** `NumbersStep` calls `find_numbers_de` for German and `find_numbers` otherwise (`numbers.py:345-346`). `StatisticsStep` has `_german` and `_english` (`statistics.py:300,319`). Units and abbreviations come from tables: `data/en|de/units.toml` and `abbreviations.toml`.
5. **Steps share readings.** When a rule must know what another step will say (for example that the units step reads "x" as "times"), it asks `readings_of(step, text, language)` or `words_of` in `readings.py` (#1107).
6. **The runner** (`run_steps`) applies the edits and builds the listening script as `ScriptPiece`s.
7. **Checks.** `tests/unit/test_textprep_regression.py:59` compares each case's script with `expected`. Test `:225` runs the steps a second time (`read_twice`) and asserts nothing changes. Test `:250` checks that the utterances are cut the same on both runs.

## Key concepts

- **Text step / Edit.** A text step is one rule set that proposes edits. An edit is `remove`, `replace`, `pause`, `ask` or `move`, and always carries a reason and a step id (`core/edits.py:48-72`; GLOSSARY.md:43-49). Reasons quote the printed form, for example `range "3–5" read with "to"` (`notation.py:332-338`, D-175).
- **Reading.** What the built-in steps say for a span of printed text in one language (GLOSSARY.md:51). It is offered through `readings.py`, so a step's own edits and what other steps expect of it come from the same function and cannot drift apart.
- **Unread span.** Printed text a step removes (a link, a citation), so a second run no longer sees it (GLOSSARY.md:55). Unread spans follow the job's switches, while readings assume the defaults (`docs/decisions/2026-12-02-1516.md`).
- **Second run.** The steps run again over the listening script as if it were printed. A reading is stable when the second run speaks the same words (GLOSSARY.md:59, D-577). This explains much of the code's complexity: many rules exist only so that "2019 kg" reads the same before and after it has become "2,019 kilograms".
- **Edition signal** (D-812). A bracket such as "(1988/2019)" shows that the document cites two editions. Only then is "(153/150)" read as a page pair (`citations.py:edition_signal`, line 403).
- **Label words.** Words such as "Figure", "Table", "Kapitel" make the next number a label. No unit is read after them ("Figure 2 A"), and a Roman numeral after them is read as a number (`units.toml [words] labels`; `notation.roman_candidates`).
- **Fold.** `notation.fold` maps maths letters such as "𝑝" to plain "p" without changing the text's length, so "𝑝 < .05" is found too (`notation.py:203`).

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
| src/sci2audio/textprep/footnotes.py | 1365 | `FootnoteStep`, `FootnoteTextStep`, `AffiliationMarkStep`, `FootnotePlaceStep`, `superscript_citations` |
| src/sci2audio/textprep/references.py | 275 | `ReferenceListStep`: leaves the reference list out, with or without a heading |
| src/sci2audio/textprep/notation.py | 510 | Shared helpers: `Candidate`, `pick`, `fold`, Roman numerals, ranges, ratios, `squared`, `odds_ratios` |
| src/sci2audio/textprep/abbreviations.py | 361 | `AbbreviationStep`, driven by `data/<lang>/abbreviations.toml` |
| src/sci2audio/textprep/slashes.py | 265 | `SlashStep`: a slash between words read "and"/"und" or "or"/"oder" |
| src/sci2audio/textprep/readings.py | 1105 | What each step reads; the second-run views |
| src/sci2audio/textprep/registry.py | 112 | `BUILT_IN_STEPS` order |
| src/sci2audio/testing/regression.py | 278 | Case format, `run_case`, `second_run`, `read_twice` |
| scripts/second_run.py | 49 | Command-line tool to compare a text's first and second run |
| tests/regression/english.toml / german.toml | 5989 / 5301 | 403 / 324 cases |
| tests/regression/line-end-hyphens-en/de.toml | 593 / 54 | 14 / 1 cases |
| tests/sentences/*.txt | 968 total | Hand-checked sentence starts (D-715, D-719) |

## Data shapes

- **`core.Edit`** (`core/edits.py:48`): `span`, `kind`, `reason`, `step`, `replacement=""`, `to=None`. A `replace` edit needs a replacement, and a `remove` edit must have none.
- **`notation.Candidate`**: `start`, `end`, `replacement`, `reason`.
- **Regression case (TOML)** (`testing/regression.py:3-33`):
  - Required: `id` (kebab-case), `audit` (row of the English audit, or 0), `issue`, `goal`, `blocks`, `expected`.
  - Optional: `language`, `sections`, `switched_off`, `utterances`.
  - A block may give `runs = ["The effect was small.", { sup = "1" }, " It held."]` in place of `text`, plus `page` and `pictures`.
  - Field use in english.toml: `utterances` 34 times, `sections` 21, `switched_off` 11.
- **Unit entry** (`data/en/units.toml` header): `printed`, `singular`, `plural`, `length`, `per_only`, `not_before_word`, `region`. There is also a `[words]` table with "per", "square", "approximately", "times" and `labels`.
- **Abbreviation entry** (`data/en/abbreviations.toml`): `printed`, `reads`, `before` (one of `anything`, `number`, `label`, `word`, `date`, `law`), `can_end_sentence`, `exact_case`, `before_year`.
- **Sentence set** (`tests/sentences/README.md`): one sentence per line. `~ ` marks a start that counts either way, `---` marks a gap, `@page N` marks a page. `known-errors.toml` holds `[[error]]` entries (`kind` FP/FN, `at`, `class`, `issue`, `why`) and `[floors.en]`/`[floors.de]` precision and recall, both 1.000 now.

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
19. `slash-dates-en-us` / `-en-gb`: "03/12/2019" → "March 12, 2019" (en-US) or "3 December 2019" (en-GB). "03/12/19" and "13/13/2019" stay as printed.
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
34. `citations-page-pairs-after-an-edition-signal-read`: "(153/150)" → "(page 153, or 150)". This happens only because the same text has "Ruthard (1988/2019)".

**Links**
35. `url-and-e-mail`: "Data are available at https://doi.org/10.1007/s10578-016-0626-7 and www.example.org/data. Contact: j.doe@uni-example.edu." → "Data are available."
36. `doi-forms`: "…listed as doi:10.1000/xyz123. … archived (DOI: 10.1038/s41565-023-01470-8)." → "…listed. … archived."
37. German `de-links-preposition-before-a-link`: "Die Daten sind unter https://x.org/d verfügbar." → "Die Daten sind verfügbar."

**Footnotes**
38. `footnote-with-superscript-mark`: runs `['The effect was small.', {sup='1'}, ' It held in both groups.']` plus a note "1 Measured with the short form." → three lines: "The effect was small." / "Footnote 1. Measured with the short form." / "It held in both groups." The note is moved after its sentence (#213). In German the note is introduced with "Fußnote 1.".

**Abbreviations**
39. `abbreviations-latin`: "E.g., the first model, i.e. the baseline, did worse; cf. the second, viz. the large one." → "For example, the first model, that is the baseline, did worse; compare the second, namely the large one."
40. `abbreviations-labels`: "Eq. (8) and eq.(1), see Figs. 2 and 3, … Sec. III, … App.B." → "Equation (8) and equation (1), see Figures 2 and 3, … Section 3, … Appendix B."
41. German `de-abbreviations-u-a-before-a-year`: "Laut Müller u. a. (2019) gilt das u. a. in Berlin." → "Laut Müller und andere gilt das unter anderem in Berlin."

**Logic arrows**
42. `implication-arrows-between-operands`: "If A ⇒ B and B ⇐ C, then A ⇔ C" → "If A implies B and B is implied by C, then A if and only if C"

**Slashes**
43. `a-slash-between-words-reads-and`: "We mean schools/clubs/centres." → "We mean schools, clubs and centres."; "yes/no" → "yes or no".
44. German: "Die Sozial-/Kulturpädagogik am Ein-/Ausgang" → "Die Sozial- und Kulturpädagogik am Ein- und Ausgang".
45. Stays as printed: "120 words/min", "3 dollars/user", "Die Lehrer/Innen und Mitarbeiter/In."

## Numbers

All counts were made with light commands only (`wc -l`, `grep -c`, a `tomllib` read).
- **12 rule modules: 12,506 lines** (`wc -l`). The biggest is `citations.py` (3,295), then `numbers_de.py` (1,924).
- **Regression cases:** english.toml 403, german.toml 324, line-end-hyphens-en 14, line-end-hyphens-de 1, so 742 in all (`grep -c '^\[\['` and `len(tomllib…['case'])`).
  - Issues with the most English cases: #66 (citations and links, 43), #68 (units and abbreviations, 29), #67 (numbers and statistics, 20).
  - German: #113 (units and abbreviations, 30), #130 (numbers and statistics, 16).
- **Second-run exceptions:** 5 cases in `SECOND_RUN_EXCEPTIONS` (strict xfail) and 4 in `SECOND_RUN_CUT_EXCEPTIONS` (`tests/unit/test_textprep_regression.py:27-55`).
- **Unit table:** 169 `[[unit]]` and 3 `[[magnitude]]` entries over en and de (en 96 lines starting `[[`, de 76).
- **Abbreviation table:** 37 English and 79 German entries (`grep -c '^\[\['`).
- **Sentence sets:** 9 text files, 968 lines. `known-errors.toml` lists 4 errors, and both floors are 1.000.
- **Decision files:** 82 in `docs/decisions/` (`ls | wc -l`). The archive `docs/decisions.md` has 43 lines.
  - 48 lines across the decision files say "decided by Claude", "decided by the agent", "lead session" or "coordinator"; 31 say "ruled by Colin" (grep counts).
- **Commits per module** (`git log --oneline | wc -l`): citations 45, numbers 36, numbers_de 36, units 37, statistics 30, notation 21, footnotes 17, links 17, abbreviations 16, statistics_de 10, references 5, slashes 4.
- **Test functions** (grep of `def test_`, files overlap): `test_textprep_citations*` and related 117, `units`/`abbreviations` files 85, `statistics` 62, `numbers` 59, `test_textprep_slashes.py` 8 (that file's main test is parametrized with about 30 printed → said pairs).

## Design decisions and their reasons

- **D-57, faithful text.** Steps propose marked edits, never silent rewrites. Each step reads the printed text, which is why `readings.py` exists (#1107).
- **D-54, D-176.** Ordinary numbers stay digits, because the voice front end (misaki) reads them well. Rules act only where it fails (`numbers.py:6-8`).
- **D-577, second run.** Output must be stable when the steps run over it again. Every regression case checks this. The D-number's own text is in an archive (`governance/kb/decision-log.md`, named in `docs/decisions.md:2`) that is not in the repo.
- **D-150.** The characters and hyphenation steps run last, so the rules before them see printed forms such as ligatures and maths letters.
- **D-171 to D-173, D-175** (citations; reasons quote what was printed). **D-182** (four-digit counts), **D-183** (ranges), **D-184** (trailing zeros), **D-186** (ratios and fractions), **D-187** (powers), **D-188** (ISO dates), **D-189** (grouped digits), **D-185** (Roman numerals), **D-177 to D-181** (statistics), **D-236 to D-242** (units; D-238 is British spelling), **D-227 to D-235** (abbreviations; D-234 is the sentence end), **D-167 to D-170** (links), **D-142 / D-558** (footnote categories and placement), **D-146** (reference list), **D-478 / D-479** (German decimals and years), **D-812** (edition page pairs), **D-816** (slashes).
- **Recent rulings, each a file named `docs/decisions/<date>-<issue>.md`:**
  - `2026-12-01-131.md`: the order of a slash date follows the language tag's region alone, never the voice's accent.
  - `2026-12-01-114.md`: en-US reads "meter", other English tags read "metre".
  - `2026-11-28-1231.md`: any dash between Roman numerals after a keyword is a range ("Chapter I — V" is "Chapter 1 to 5").
  - `2026-11-28-1237.md`: "words/min" is a rate and stays as printed.
  - `2026-11-28-1250.md`: German gender forms such as "Lehrer/Innen" stay as printed.
  - `2026-11-29-563.md`: "2019 kg" reads "2,019 kilograms".
  - `2026-11-29-845.md`: in a grammar paper "⇒" reads "derives".
  - `2026-11-29-867.md`: a logic arrow reads its words between any operands.
  - `2026-11-29-1328.md`: a statistic read by name counts as words for the slash rule.
  - `2026-12-02-1516.md`: unread spans follow the job's switches.
- **What a decision file looks like.** Each is one dated line. It states a reading edge case precisely, gives examples in both languages, and says who decided ("ruled by Colin at triage…" or "decided by Claude under Colin's go-ahead … Colin may overrule"). Most exist to keep the second run stable.

## Diagram ideas

1. **Inline step pipeline.** One line of boxes in run order, each labelled with an example:
   - Hidden runs → Links ("https://…" removed) → Citations ("[12]" removed or "reference 12") → Footnote marks → Affiliation marks → Statistics ("p < .05" → "p less than .05") → Numbers ("3–5" → "3 to 5") → Units ("mg/kg" → "milligrams per kilogram") → Abbreviations ("e.g." → "for example") → Slashes ("yes/no" → "yes or no") → Unicode → Line-end hyphens → Footnote place (move).
   - A side note: "on overlap the earlier step wins".
2. **One sentence through the rules.** Input: "The groups differed, t(34) = 2.45, p = .021 [12]."
   - Citations removes "[12]".
   - Statistics replaces "(34)" with " of 34" and "=" with "equals".
   - Output: "t of 34 equals 2.45, p equals .021." Mark each span with its edit kind and reason.
3. **The second-run loop.** Document → `run_steps` → script → `rebuilt_from_script` → document′ → `run_steps` → script′. A comparison diamond reads "same?": if yes, stable (D-577); if no, test fails. Add a side branch for `scripts/second_run.py`, which prints SAME or DIFF.
4. **Language fork.** `NumbersStep.find` → language "de"? If yes, `find_numbers_de` ("2,45" → "2 Komma 4 5"); if no, `find_numbers` ("2.50" → "2 point 5 0"). Both use `notation.py` (Roman numerals, ranges, `pick`). Draw the same fork for `StatisticsStep` with `statistics_de.py`.

## Surprising or easy-to-misunderstand things

- **Many numbers are left alone on purpose.** "In 2019 studies used the 2019 guidelines; we select 1000 examples on a GTX 1080 Ti." comes out unchanged. The voice already reads these well (D-54).
- **"1.00" becomes "1 point 0 0"**, because misaki would drop the zeros (D-184). Without a leading digit, ".050" stays as printed.
- **"et al." is not spelled out.** misaki already reads it (abbreviations.toml header, D-231/232).
- **A citation can be kept** where the sentence needs it: "discussed in [26, …]" becomes "references 26, …", and "Wie in [12] gezeigt" becomes "Wie in Quelle 12 gezeigt".
- **A Roman numeral pair can stay as printed.** In `de-numbers-roman-and-labels`, "Teil II und III der Studie" becomes "Teil 2 und 3", but "dazu Teil II und III." at the sentence end stays as printed (run-before-full-stop rule, decisions.md 2026-11-24 #996).
- **"10:30" stays "10:30"** (a time), while "3:1" becomes "3 to 1".
- **The slash-date format follows the language tag's region.** Plain `en` leaves "03/12/2019" as printed.
- **Rules depend on each other through readings.** For example, the slash rule reads "z. B./u. a." as "zum Beispiel und unter anderem", because it counts the abbreviation by its read words. Much of the code's size comes from keeping first and second runs equal, not from the basic readings.
- **`scripts/second_run.py`** (49 lines) runs one paragraph, or a heading with `--heading`, through `run_steps(..., strict=True)`. It rebuilds the document from the script with `rebuilt_from_script` and runs the steps again. It prints `SAME` with the reading, or `DIFF` with both runs, and exits with status 1 on any difference. Its docstring calls it "the quick look before a regression row for a text rule (#1227)". Example call: `uv run python scripts/second_run.py en "It is 3x-2 here." "A=-3"`.
- **Known second-run failures are tests too.** Five cases are listed as strict xfail. One is `maths-italic-letter-after-a-number-is-no-unit`, for which "the owner decides, #1082". A fix makes the xfail fail, so the entry has to be removed.
- **Reasons are always in English**, even in a German job (`numbers_de.py:9`).
