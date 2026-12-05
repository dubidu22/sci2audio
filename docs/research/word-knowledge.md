# Word knowledge in the text steps: where we guess, what exists, what it buys

Research for #1334 (ruling of 4 Dec 2026 in the issue). It answers the issue's five questions
and prepares [ADR 0003](../adr/0003-word-knowledge-in-text-steps.md), which proposes whether
D-149 ("line-end hyphens without a word list", `governance/kb/decision-log.md`) is kept or
amended. Nothing here changes a step, a list, a dependency or a golden file.

Measured on commit `a8bfed4` (main, 5 Dec 2026). Every accuracy figure names its truth file,
or is marked **agent sample**: Claude's judgment of a sample, not hand-checked truth.

## Summary

- **Where we guess (Q1).** Thirteen decisions rest on a short word list or a word heuristic.
  Only line-end hyphens have hand-checked truth: 488 of 495 English corpus hyphens read right
  (7 misses, `tests/regression/line-end-hyphens-en.toml`), 38 of 38 German
  (`line-end-hyphens-de.toml`). The other decisions decide from closed lists of readings
  (abbreviations, units, acronym pronunciations) or from structure; a general dictionary does
  not hold what they need. The one other decision a vocabulary could touch, a sentence end
  after an initial, went wrong in 10 of 40 corpus cases (agent sample), 4 of them for a
  reason no word list changes.
- **What exists (Q2).** Of the resources the ruling names, only the MIT TeX patterns
  (British English, German 1996), the GPL German Hunspell dictionary and the word list inside
  misaki, which sci2audio already ships, pass `.claude/rules/licences.md` as written. The
  American hyphenation patterns, which are what the corpus papers were set with, carry a
  permissive notice that has an SPDX id (`FSFAP-no-warranty-disclaimer`) that is not on the
  allowed list. SCOWL, Hunspell en_US and LibreOffice's pattern files state no SPDX id;
  wordfreq is CC BY-SA 4.0 and DeReWo forbids commercial use.
- **What it buys (Q3).** One resource pays its way: the American TeX patterns, asked only
  where today's rule falls back to joining, keep a hyphen where the break is no hyphenation
  point of the joined word. Against the English truth: **4 fixed, 0 newly broken, 488 → 492
  of 495** (98.6% → 99.4%). They also settle #1336 ("burnin" has no break after "burn"). Word
  lists do worse: misaki's lexicon nets +2 (5 fixed, 3 broken), an old local Hunspell en_US
  +2 (5, 3), Webster's 1934 list −1. German: no resource changes a reading (0 misses today).
  The MIT British patterns, used on these American-hyphenated papers, break 29: the patterns
  must be the ones the typesetter used, and a document can tell which (Q3, "Which patterns").
- **Without a resource (Q4).** The document's own spelling already settles 374 of 495 English
  and 19 of 38 German hyphens; it does not settle sentence starts (a paper rarely prints the
  word in lower case too). A doubt for the optional AI chooser (ADR 0002) fits the hyphen
  question and the German ordinal, not the cutter or the closed lists.
- **Recommendation (Q5).** Ship the American TeX patterns as a veto on the default join,
  English only, if Colin accepts their licence; otherwise stay dictionary-free and raise a
  doubt for the #1336 shape. Everything else stays dictionary-free.

## How it was measured

Nothing was downloaded. Every resource measured was already on this machine; resources that
were not are described from their primary source and marked **not measured**.

1. Each corpus paper (`tests/corpus/papers/*.pdf`, 9 files) was extracted once with
   `build_document(extract_pdf(path))` under the one-heavy-run lock, and the documents
   pickled to a scratch folder outside the repo.
2. The line-end-hyphens step ran on each document as the test
   `tests/unit/test_textprep_hyphens.py::test_every_corpus_line_end_hyphen_reads_as_checked_by_hand`
   runs it (`StepContext(doc.language)`); each hyphen's reading was compared with the truth
   triple in document order. Today's rule reproduces the 7 listed misses, so the harness
   agrees with the test.
3. A variant wraps `LineEndHyphenStep._decide`: it calls the rule unchanged and, only where the
   rule's own edit says which path decided, may turn that edit into the other reading. Paths
   are read from the edit's reason: rule 1 ("next to a digit or mark"), rule 3 ("the document
   prints it so"), the #423 join ('the document prints "…"'), rules 4 and 5 ("a compound",
   "an adjective pair"), rule 6 (a join with no reason). With *last* the last part before the
   hyphen and *first* the first part after it, as printed (no accent folding), lower case:
   - **A, word list as a last resort** (rule 6 only): keep the hyphen when *last + first* is not
     in the list and *last* and *first* are (each 2 letters or more).
   - **B, word list before the look rules** (rules 4, 5 and 6): keep when "*last*-*first*" is in
     the list; else join when *last + first* is; else keep when both parts are; else the rule.
   - **P, patterns as a veto** (rule 6 only): keep when the break after *last* is not a
     hyphenation point of *last + first* (left and right minimum 1, the TeX `\hyphenation`
     exceptions honoured).
   English lists and patterns act on English documents only, German patterns on German ones.
4. The same variants ran on the 35 regression cases whose blocks hold a line-end hyphen
   (`tests/regression/english.toml`, `german.toml`, loaded with
   `sci2audio.testing.regression.load_cases`). Their `expected` readings are the ruled ones,
   so any changed decision there counts against the variant unless the case pins a known
   miss.
5. Pattern files were loaded with Pyphen 0.17.2's matcher (a copy of the user-site package
   already installed, outside the repo); TeX files were converted to Hyphen's `.dic` format by
   taking the `\patterns{…}` body as is.
6. Speed: one lookup timed over 100 000 calls; loading timed once (Apple M4, Python 3.12).

What was measured, with its SHA-256:

| Resource | File | Bytes | SHA-256 |
|---|---|---|---|
| Liang/Knuth plain TeX patterns (Tectonic bundle v33 cache) | `hyphen.tex` | 27 860 | `2c18acdc04c1a066aeb1759905e7ca449f0616c314b5ed6aebe55b9d4a89b8d4` |
| hyph-utf8 American English, version 2005-05-30 | `hyph-en-us.tex` | 34 128 | `f4ffcd96c5cbc886bdad23f95dcae8edc3cd3620eae62f7946eceda97c4e68f8` |
| hyph-utf8 British English, version 1.0a | `hyph-en-gb.tex` | 58 474 | `e95bb4ab350f620c41c231c4785d7bdb4f91949d3e631b30e08b3ead3c340a52` |
| hyph-utf8 German 1996, version 2021-02-26 | `hyph-de-1996.tex` | 261 255 | `162ae879d2e61112bf7ab37b2bf47027e3df409f2641fb9b8cd6e6388c6d547d` |
| LibreOffice en_US patterns, version 2011-10-07 (in Pyphen 0.17.2) | `hyph_en_US.dic` | 106 414 | `486fb6840b1049d5d252ef784be11cd4dc2be0bf296568b74b41e4f4e17cba7d` |
| LibreOffice en_GB patterns, version 2011-10-07 (in Pyphen 0.17.2) | `hyph_en_GB.dic` | 107 031 | `9fdc97f7faabcda30c15a9d53bc7fbf21daec795fb3c9a9588f7bdb30c563f41` |
| LibreOffice de_DE patterns, version 2017-01-12 (in Pyphen 0.17.2) | `hyph_de_DE.dic` | 1 093 611 | `2e2f5ffea6bc53f67ffe8c076921c7b1b34a2ec2b9ec57a4608374bb65a1a1e1` |
| misaki 0.9.4 lexicon (already shipped with the app) | `us_gold.json`, `us_silver.json`, `gb_gold.json`, `gb_silver.json` | 12 602 436 | `dc414872…`, `de8f67be…`, `29e62f4b…`, `48131e2d…` |
| Hunspell en_US, an older SCOWL-based copy found on this machine (in a third-party app's folder; version unknown) | `en_US.dic`, `en_US.aff` | 696 131, 3 045 | `b88263b1637b124d516dd3518a83a19e91dc73db6bf30d05e3aceb30e6ff4604`, `1d1a827ce91d9eb061d5954ba325f8a538b386bd70704af431fbaac1c8e9623a` |
| Webster's Second International (1934), macOS `/usr/share/dict` | `web2` | 2 493 885 | `be41ad97963bf8dabedd5871d5d691596175269d540956b0f9965a885c2bbab9` |

The misaki lexicon's four files: 210 841 distinct lower-case entries. The Hunspell copy was
expanded with its own prefix and suffix rules (one level, cross products where allowed, no
compounding): 149 453 forms. web2: 234 456 lower-case words.

To repeat it on another machine, the current upstream files are at the URLs in Q2; the
results for files other than the ones hashed above may differ.

## Q1: where do we guess today?

The corpus is the 9 papers of `tests/corpus/papers/` (8 English, 79 pages; 1 German, 13
pages). "Fires" counts accepted edits of a full built-in run on that corpus, or calls of the
decision where it makes no edit.

| # | Step id (module) | What it guesses | List or heuristic | Size | Fires on the corpus | Error rate |
|---|---|---|---|---|---|---|
| 1 | `line-end-hyphens` (`hyphens.py`), rule 3 | A split word or a real hyphen | The document's own spelling (D-149) | run time | en 374, de 19 | in the row-6 total |
| 2 | `line-end-hyphens`, rule 2 | A suspended hyphen ("pre-/and post-test") | Conjunctions | en 3; de 9, 4 short forms, 1 pair | en 0, de 0 | in the row-6 total |
| 3 | `line-end-hyphens`, rules 4 and 5 | A compound by its look | One letter or a capital, chain words, "self", `SECOND_WORDS` | chain en 11, de 30; `SECOND_WORDS` 16 | en 7, de 1 | in the row-6 total |
| 4 | `line-end-hyphens`, rule 4 (#423) | A hyphenated word split again ("non-differen-/tiable") | The document's own parts | run time | en 0 | in the row-6 total |
| 5 | `line-end-hyphens`, rule 5 German (#223) | An adjective pair ("deutsch-/französischen") | Adjective endings and inflections | 11 endings, 5 inflections | de 0 | in the row-6 total; #424 shape pinned wrong on purpose (`de-hyphen-adjective-pair-not-covered`) |
| 6 | `line-end-hyphens`, rule 6 | Everything else is a split word | Join | – | en 107, de 18 | **en 7 of 495 wrong** (`line-end-hyphens-en.toml`), **de 0 of 38** (`line-end-hyphens-de.toml`) |
| 7 | `abbreviations` (`abbreviations.py`, `data/*/abbreviations.toml`) | Which abbreviation reads in full, and before what | List with a context per entry | en 37 entries / 44 forms; de 79 / 107 | 244 | agent sample: 40 of 40 right |
| 8 | cutter (`utterances.py`, `data/*/sentence_openers.toml`) | Does a sentence end after an initial or "U.S."? (#477) | Sentence openers | en 92, de 195 | 38 calls (en) | agent sample: 29 of 38 right (below) |
| 9 | `numbers` German (`numbers_de.py`, the same list) | An ordinal before a noun, or a number ending a sentence ("3. Sieger" / "3. Die") | Sentence openers | de 195 | 2 calls | agent sample: 1 of 2 right ("Abb. 1. PrivacyScore" is a sentence end the list misses) |
| 10 | cutter, long sentences (#460) | Where a clause starts after a comma | Clause openers | en 27, de 47 | not counted (only sentences over the voice's limit) | no truth; not sampled |
| 11 | `acronyms` (`acronyms.py`, `data/*/acronyms.toml`) | How a short form is said ("BERT" as "Bert"); which words give a long form no letter; plural and article guesses | Pronunciation list; small words; ending lists | said 5, spelled 3 (de 4); small words 5 each; 16 + 10 + 8 endings; 46 German genitive words | 185 (28 by the pronunciation list) | agent sample: 28 of 28 pronunciations right |
| 12 | `units` (`units.py`, `data/*/units.toml`) | Unit or word ("in", "a", "pm", "M"); "x" read as "times"; a letter a unit or a variable (doubt, #1655) | Unit table; "x" only between or after numbers | en 93 units, de 76 | 34 | agent sample: 31 of 31 acceptable (3 set products "×" read "times", where some readers say "cross") |
| 13 | `citations` (`citations.py`) | Names in a citation, a season or month or a name ("(Sommer, 2019)", doubt #1653) | Period words, month words, name leads | en 8 periods + 24 month words; de 42 + 21 period words, 25 name leads | 258 | agent sample: 43 of 43 right (20 "year not read" + 23 "part of the sentence") |

Smaller lists that decide readings but hold no general vocabulary: `slashes` (opposites,
joining words, 24 rate words; 30 fires, agent sample 30 of 30 acceptable, "feared/advocated"
read "and" debatable), `numbers` (54 year words, 7 irregular plurals, 18 software names, 19
structure keywords), `statistics` (23 + 10 words naming a statistic), `footnotes` (104
element symbols, 34 months, 90 function names), `links` (110 sentence words).

**The agent sample for rows 8 and 9** (all 40 calls on the corpus, 38 English and 2 German):
30 read as a careful reader would. 6 miss a sentence end because the next word is not on the
list: "semiring W. Note that"
(3 times, the same sentence read in three places), "replaced by Y. Defining", "two indexing N.
Computing", and the German "Abb. 1. PrivacyScore ist". 4 cut a heading after its letter
because the heading's first word is a listed opener ("B. What the Listener Hears", "B. Why
the Numbers…", "C. What the Listener Does Not…", "D. Other Numbering Styles"), which no word
list changes. A word list tried on the 22 calls inside sentences (misaki's lexicon: a capital
word whose lower-case form is in it and that has no capitalised entry of its own opens a
sentence) fixes the 5 English misses and cuts 3 new places wrongly ("The heading
I. Introduction starts", "II. Method followed by A. Setup tells", twice); on headings it
would add a cut after every label whose title starts with a common word. Net +2 on the sample,
with the heading cuts uncounted: no case for a resource here.

What the rows have in common: rows 7, 11, 12 and 13 need **readings**, not vocabulary ("Eq." as
"Equation", "BERT" as "Bert", "eV" as "electronvolts", "summer" as a period word). No
dictionary in Q2 holds them; they stay hand-written lists under D-229 and D-573. Rows 8 to 10
are about structure as much as words. Only rows 1 to 6 ask "is this a word of the language?",
which is what a vocabulary answers.

## Q2: what exists?

The gate is `.claude/rules/licences.md`: allowed are MIT, BSD, Apache-2.0, ISC, MPL-2.0, LGPL,
GPL-2.0-or-later, GPL-3.0, CC0, CC BY, OFL-1.1 (fonts), public domain; a licence with no SPDX id,
or one outside the list, counts as refused.

| Resource | Licence at the source (SPDX) | Gate | Packed size | Offline | Last release or commit |
|---|---|---|---|---|---|
| **Hunspell en_US / en_GB** (SCOWL-based, LibreOffice `dictionaries/en`) | "Permission to use, copy, modify, distribute and sell these word lists … for any purpose is hereby granted without fee", plus parts "covered by [Ispell's] BSD license" ([README_en_US.txt](https://github.com/LibreOffice/dictionaries/blob/master/en/README_en_US.txt)); no SPDX id stated | **refused** (no SPDX id) | not established from the source; an older local `en_US.dic` is 696 131 bytes | yes | SCOWL 2020.12.07 ([README_en_US.txt](https://github.com/LibreOffice/dictionaries/blob/master/en/README_en_US.txt)) |
| **Hunspell de_DE** (`de_DE_frami`, upstream igerman98 by Björn Jacke) | "lizenziert unter der GNU GPL, Version 2 oder 3" ([README_de_DE_frami.txt](https://github.com/LibreOffice/dictionaries/blob/master/de/README_de_DE_frami.txt)): GPL-2.0-only OR GPL-3.0-only | **passes** (GPL-3.0) | not established; not measured (not on this machine) | yes | not stated in the README; [igerman98](https://www.j3e.de/ispell/igerman98/) names no date on its page |
| **Pyphen** (code) | `GPL-2.0-or-later OR LGPL-2.1-or-later OR MPL-1.1` ([PyPI JSON](https://pypi.org/pypi/pyphen/json)) | **passes** (LGPL-2.1-or-later) | wheel 2 093 883 bytes, all languages ([PyPI JSON](https://pypi.org/pypi/pyphen/json)) | yes | 0.19.0, 30 Nov 2026 ([PyPI JSON](https://pypi.org/pypi/pyphen/json)) |
| Pyphen's bundled **LibreOffice patterns** en_US, en_GB | "BSD-style. Unlimited copying, redistribution and modification of this file is permitted with this copyright and license information" (`README_hyph_en_US.txt`, `README_hyph_en_GB.txt` in Pyphen; Pyphen says the files come unmodified from LibreOffice, [Pyphen README](https://github.com/Kozea/Pyphen)); no SPDX id | **refused** (no SPDX id) | 106 414 / 107 031 bytes | yes | version 2011-10-07 (file README) |
| Pyphen's bundled **LibreOffice patterns** de_DE | "Adaptions … are licensed under the GNU Lesser General Public License (LGPL 2 or later)"; the patterns it adapts ("dehyphn.tex") are LPPL (`README_hyph_de.txt`) | **refused** (LPPL is not on the list; mixed origin) | 1 093 611 bytes | yes | version 2017-01-12 (file README) |
| **TeX hyph-utf8, American** (`hyph-en-us.tex`, Kuiken's `ushyphmax`) | "Copying and distribution of this file, with or without modification, are permitted in any medium without royalty provided the copyright notice and this notice are preserved" (file header): word for word [`FSFAP-no-warranty-disclaimer`](https://spdx.org/licenses/FSFAP-no-warranty-disclaimer.html) | **refused as written** (permissive, but not on the list): Colin's ruling | 34 128 bytes, 18 240 gzipped; 4 938 patterns | yes | version 2005-05-30, patterns unchanged since 1990 (file header); repository last commit 24 Feb 2026 ([tex-hyphen commits](https://github.com/hyphenation/tex-hyphen/commits/master)) |
| **TeX plain `hyphen.tex`** (Liang/Knuth; what TeX Live loads for `english`, "do not change!", `language.dat` lines 27 to 38 in the Tectonic bundle) | "Unlimited copying and redistribution of this file are permitted as long as this file is not modified. Modifications are permitted, but only if the resulting file is not named hyphen.tex" (file header): close to [`Knuth-CTAN`](https://spdx.org/licenses/Knuth-CTAN.html), not word for word | **refused** (no exact SPDX id) | 27 860 bytes, 14 780 gzipped; 4 447 patterns | yes | frozen: the header says "NOT TO BE CHANGED IN ANY WAY!" |
| **TeX hyph-utf8, British** (`hyph-en-gb.tex`) | "licence: name: MIT" (file header); built from an OUP word list that "may not be redistributed", while the patterns "may be freely distributed" | **passes** (MIT) | 58 474 bytes | yes | 1.0a, 2005 (file header) |
| **TeX hyph-utf8, German 1996** (`hyph-de-1996.tex`, Trennmustermannschaft, from the `wortliste` project) | "licence: name: MIT" (file header) | **passes** (MIT) | 261 255 bytes, 116 435 gzipped | yes | version 2021-02-26 (file header) |
| **SCOWL** (Kevin Atkinson) | "The combined work is freely available under an MIT-like license. See the file Copyright for details" ([SCOWL v2 README](https://github.com/en-wl/wordlist/blob/v2/README.md)); no SPDX id | **refused** (no SPDX id; as in D-149) | about 500 KB derived list (D-149); not measured | yes | v2 branch, changes noted 2026-06-24 ([SCOWL v2 README](https://github.com/en-wl/wordlist/blob/v2/README.md)) |
| **wordfreq** (Robyn Speer) | code Apache-2.0; data "may be redistributed under a Creative Commons Attribution-ShareAlike 4.0 license" ([README](https://github.com/rspeer/wordfreq)): CC-BY-SA-4.0 | **refused** (CC BY-SA, as in D-149) | wheel 56 834 549 bytes ([PyPI JSON](https://pypi.org/pypi/wordfreq/json)) | yes | 3.1.1, 21 Nov 2023; "the data is unlikely to be updated again" ([README](https://github.com/rspeer/wordfreq)) |
| **German frequency list: Leipzig Corpora Collection** | could not be read at the source (the site's [download page](https://wortschatz.uni-leipzig.de/en/download) answers automated readers with a proof-of-work wall); a search summary of its [terms of usage](https://wortschatz.uni-leipzig.de/en/usage) says download corpora are CC BY and other data CC BY-NC | **not settled**: counts as refused until the licence is read at the download page | not established | yes | not established |
| **German frequency list: DeReWo** (IDS Mannheim) | the [IDS page](https://www.ids-mannheim.de/en/s/corpus-linguistics/projects/methods-of-analysis/corpus-based-lemma-and-word-form-lists/) refused the request (HTTP 403); its terms as found by search say commercial use is prohibited | **refused** (non-commercial) | not established | yes | not established |
| **misaki lexicon** (`us_gold`, `us_silver`, `gb_gold`, `gb_silver`; in the app since D-54) | package Apache-2.0 ([misaki](https://github.com/hexgrad/misaki), `LICENSE` in the wheel); the source of the entries is not stated in the [README](https://github.com/hexgrad/misaki) or [EN_PHONES.md](https://github.com/hexgrad/misaki/blob/main/EN_PHONES.md) | **passes** on the package licence, with an open provenance question | 12 602 436 bytes unpacked, 2 960 518 gzipped; **already installed**, so 0 bytes added | yes | 0.9.4 (installed) |
| **Webster's Second (1934)**, `/usr/share/dict/web2` | "The 1934 copyright has lapsed, according to the supplier" (`/usr/share/dict/README`) | public domain by the supplier's word; no SPDX id | 2 493 885 bytes | yes | maintained by FreeBSD as "current [American] English spellings" (README) |
| **espeak-ng dictionaries** (`en_dict`, `de_dict`; in the app since #211) | GPL-3.0-or-later (`THIRD_PARTY_LICENSES.md`) | **passes**, already shipped | 168 204 / 69 277 bytes, compiled | yes | espeakng-loader 0.2.4 (installed) |

espeak-ng's dictionaries hold pronunciation exceptions in a compiled hash table, not a
vocabulary: they cannot say whether "burnin" is a word. Not measured.

## Q3: what does it buy?

All figures are net, against `tests/regression/line-end-hyphens-en.toml` (495 English
hyphens) and `line-end-hyphens-de.toml` (38 German), the way D-149 measured. "Regression" is
the number of decisions changed in the 35 regression cases with a line-end hyphen.

| Variant | English right | Fixed | Newly broken | German right | Regression changed |
|---|---|---|---|---|---|
| Today (D-149, #423) | 488 / 495 (98.6%) | – | – | 38 / 38 | – |
| **P, `hyphen.tex`** | **492 / 495 (99.4%)** | 4 | **0** | 38 / 38 (English only) | 1 |
| **P, `hyph-en-us.tex`** | **492 / 495** | 4 | **0** | – | 1 |
| P, LibreOffice en_US | 492 / 495 | 4 | 0 | – | 1 |
| P, `hyph-en-gb.tex` (MIT) | 460 / 495 | 1 | 29 | – | 2 |
| P, LibreOffice en_GB | 460 / 495 | 1 | 29 | – | 2 |
| P, `hyph-de-1996.tex` (MIT), German | – | 0 | 0 | 38 / 38 | 0 |
| P, LibreOffice de_DE, German | – | 0 | 0 | 38 / 38 | 0 |
| A, misaki lexicon | 490 / 495 | 5 | 3 | – | 0 |
| B, misaki lexicon | 491 / 495 | 6 | 3 | – | 1 |
| A, Hunspell en_US (old local copy) | 490 / 495 | 5 | 3 | – | 0 |
| B, Hunspell en_US (old local copy) | 490 / 495 | 5 | 3 | – | 4 |
| A, web2 | 487 / 495 | 2 | 3 | – | 1 |
| B, web2 | 488 / 495 | 3 | 3 | – | 2 |

**The cases.** The American patterns fix "(domain-/adaptive", "domain-/adapted",
"content-/addressable" and "passed-/through": "domainadaptive" has no hyphenation point after
"domain", so TeX did not split there; an author's hyphen did. They leave three misses:
"SciB-/ERT:" and "self-/hood;" (rules 4 and 5 keep them before rule 6 is reached) and
"side-/jump," ("side-jump" may be split after "side"). The changed regression case is
`four-digit-count-before-an-irregular-plural-split-at-a-line-end-hyphen`, whose input splits
"wo-\nmen": TeX would split "wom-en", so the case is written in a way no TeX-set paper prints,
and a build would have to rule it again. The word lists fix one or two more compounds
("side-/jump") but break words they do not know: "en-/hanced", "sub-/sequences" and the name
"Mer-/tig" (misaki), "sub-/cubic", "Kruse-/man", "Lan-/des" (Hunspell), "identify-/ing" (web2).
A name or a rare term is always outside a list, and both its parts often inside it.

**#1336.** "burn-\nin period": no American pattern set allows a break in "burnin" after "burn",
so the veto keeps "burn-in"; so does list A (both parts are words, "burnin" is not). Patterns
also keep "follow-/up" (no point after "follow" in "followup") but not "set-/up" ("set-up" is
a legal split of "setup").

**Which patterns.** The veto only works with the patterns the typesetter used. Of each paper's
join truths, the share whose break is a pattern point:

| Paper | `hyphen.tex` | `hyph-en-us.tex` | `hyph-en-gb.tex` |
|---|---|---|---|
| acl2023-chi-plue | 139 / 139 | 136 / 139 | 98 / 139 |
| acl2023-hardt-ellipsis | 70 / 70 | 70 / 70 | 53 / 70 |
| acl2023-nowak-prefix-probabilities | 68 / 68 | 68 / 68 | 53 / 68 |
| arxiv2024-arsiwalla-qualia-meaning | 77 / 78 | 77 / 78 | 64 / 78 |
| arxiv2024-liu-orbital-hall | 76 / 76 | 75 / 76 | 52 / 76 |
| joss2021-waskom-seaborn | 8 / 8 | 8 / 8 | 6 / 8 |
| joss2022-biggs-pymedphys | 1 / 1 | 1 / 1 | 1 / 1 |
| arxiv2017-maass-privacyscore (German, `hyph-de-1996.tex`) | – | – | – (35 / 35) |

`hyphen.tex` is what LaTeX loads for English unless a document asks for other patterns
(`language.dat`, above), which is why it matches best; `hyph-en-us.tex` gives the same Q3
result and states a licence with an exact SPDX id. So a document tells which patterns it was
set with: the joins its own spelling settles (rule
3) agree with the right patterns almost always (439 of 440 with `hyphen.tex`) and with the
wrong ones three times in four. A build can switch the veto on only when that agreement is
high (for example 95% of at least 20 spelling-settled joins), which would have switched it off
for every paper read with the British patterns. This is an indication, computed from the join
truths, not a measured rule; and the corpus has no English paper hyphenated by anything but
TeX's American patterns (`sci2audio-ieee-sample` is set with hyphenation off), so how often the
veto would switch off on Word- or InDesign-made PDFs is **not measured**.

**Speed.** A pattern lookup takes about 0.3 µs; all pattern files load in 7 ms; misaki's
lexicon loads in 0.10 s. The corpus has about 630 English line-end hyphens per 100 pages, of
which about 135 reach rule 6, so any variant costs well under 0.01 s per 100 pages beyond
loading.

**Not measured** (would need a download; left to Colin): the current Hunspell en_US and en_GB
(SCOWL 2020.12.07), Hunspell de_DE (`de_DE_frami`), the Leipzig German word list, and Pyphen
0.19.0's current pattern files.

## Q4: the alternatives without a resource

**(a) A document-wide word list built at run time** (what rule 3 and #423 do):

| Q1 decision | How far the document's own spelling goes |
|---|---|
| Line-end hyphens (rows 1 to 6) | Settles 374 of 495 English and 19 of 38 German hyphens today; the rest falls to the look rules and the default join. The 7 English misses are all words the paper prints only once. |
| Sentence starts after an initial (row 8) | Weak: "Note" in "semiring W. Note that" is printed nowhere else in lower case in its paper; a name is often printed in lower case in an e-mail address ("arsiwalla"), so a lower-case count would call it a word. |
| German ordinal before a noun (row 9) | Weak for the same reason: German capitalises nouns, so the paper's spelling cannot tell a noun from a sentence opener. |
| Abbreviations, units, acronyms, citation period words (rows 7, 11 to 13) | None: they need readings, which no document prints. Acronyms already use the paper's own definitions (#346). |
| Clause openers (row 10) | None: a closed class of function words, complete in a list. |

**(b) A word question raised as a doubt** for the optional AI chooser (ADR 0002, off by
default, online only when the user turns it on). A doubt fits where the rule picks between a
few readings and the meaning of the sentence decides:

- **Doubt-shaped:** line-end hyphens (keep or join: "burn-in" or "burnin"); the German ordinal
  before a capital word (numbers_de reads "3. Sieger" as an ordinal or ends the sentence);
  German adjective pairs (#424, "rot-/grüne"); a citation or a date (already a doubt, #1653); a
  unit or a variable (already a doubt, #1655).
- **Not doubt-shaped:** the cutter's sentence starts and clause cuts (they cut utterances, not
  text, and the doubt interface is for a step's edits); abbreviations, unit readings and
  acronym pronunciations (no meaning question: the reading is known or not).

A doubt for every rule-6 join would be about 135 per 100 pages, nearly all of them plain split
words; a doubt is worth raising only where the rule itself is unsure, which today it cannot
tell without a resource.

**#1336** ("burn-\nin period" reads "burnin period") is a live case. It is settled by the
American patterns' veto (Q3), or by a doubt with the chooser on; the run-time list cannot
settle it, since the paper prints neither "burnin" nor "burn-in" elsewhere.

## Q5: recommendation

| Option | Added size | Licence | Speed per 100 pages | What it changes |
|---|---|---|---|---|
| (i) Stay dictionary-free | 0 | none | 0 | Nothing: 488 / 495 and 38 / 38 stay; #1336 needs a dictionary-free rule (for example a few particles before a following word, a list like `SECOND_WORDS`) or stays open |
| **(ii) Ship `hyph-en-us.tex`** as a veto on the default join, English only, switched on per document by its own joins | 34 128 bytes (18 240 gzipped), or a converted file of about the same size; no new dependency if the 4 938 patterns are matched by a small Liang matcher in `textprep` (Pyphen would add a 2 MB wheel) | FSFAP-no-warranty-disclaimer: permissive and GPL-compatible, but **not on the allowed list**; needs Colin's ruling | under 0.01 s | Row 6 only: 4 fixed, 0 broken (488 → 492 / 495); #1336 and "follow-/up" kept; one regression case to re-rule ("wo-\nmen"); German unchanged |
| (ii') Use misaki's lexicon (already shipped) | 0 | Apache-2.0 by package; data provenance unstated | 0.1 s load | Row 6: 5 fixed, 3 broken (net +2); sentence starts: net +2 on a sample, with new heading cuts |
| (iii) Run-time list and doubts | 0 | none | 0 offline; with the chooser on, requests billed to the user's own key (ADR 0002) | The run-time list already gives what it can; doubts fix #1336-shaped spots only for users who turn the chooser on |

**Recommended: (ii), the American TeX patterns, if Colin accepts their licence; else (i) for
the default with a doubt (iii) for the #1336 shape.** The patterns are the only measured
resource with no new error on the corpus; they are small, fast, offline and frozen (unchanged
since 1990), and they answer exactly the question rule 6 guesses at: could a typesetter have
split here? `hyph-en-us.tex` is named rather than `hyphen.tex` because its licence matches
an SPDX id word for word; if Colin prefers the exact LaTeX default, `hyphen.tex` gives the
same measured result under a Knuth-style "rename if modified" notice. Word lists answer a
different question ("is this a word?"), and every list breaks
names and rare terms. German stays dictionary-free: it has no miss to fix and no resource
changed a reading. Every other Q1 decision stays as it is: what those steps lack is readings
or structure, which no resource in Q2 supplies.

The proposal, its D-149 amendment and the follow-up issues a build needs are in
[ADR 0003](../adr/0003-word-knowledge-in-text-steps.md).
