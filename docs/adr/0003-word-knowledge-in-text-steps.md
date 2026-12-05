---
status: accepted (Colin, 5 Dec 2026)
---

# English line-end hyphens may ask TeX's hyphenation patterns; no word list of the vocabulary

D-149 (12 Nov 2026) decided that the line-end-hyphens step works without a dictionary or word
list: the document's own spelling decides, then a few compound signals and two short lists,
and otherwise the word is joined. #423 extended it with the document's own parts and stayed
dictionary-free. Colin asked on 29 Nov 2026 (#1334) whether sci2audio needs real knowledge of
English and German words. The research is in
[`docs/research/word-knowledge.md`](../research/word-knowledge.md). This ADR proposes; Colin
rules. Nothing is accepted by the PR that adds it.

## What the research found

- Of the thirteen decisions that rest on a short list or a word heuristic, only line-end
  hyphens ask "is this a word of the language?". The others need readings ("Eq." as
  "Equation", "BERT" as "Bert", "eV" as "electronvolts") or structure, which no dictionary
  supplies.
- Line-end hyphens read 488 of 495 English corpus hyphens right and 38 of 38 German
  (`tests/regression/line-end-hyphens-en.toml`, `-de.toml`). All 7 English misses fall to
  rules 4 to 6, for words the paper prints only once.
- Asked only where today's rule falls back to joining (rule 6), TeX's American hyphenation
  patterns keep a hyphen where the break is no hyphenation point of the joined word: 4 fixed,
  0 newly broken, 492 of 495. Word lists net +2 at best (misaki's lexicon: 5 fixed, 3
  broken; they break names and rare terms). German patterns change nothing (no miss to fix).
- The veto works only with the patterns the typesetter used: British patterns on these
  American-hyphenated papers break 29. A document shows which patterns it was set with: its
  spelling-settled joins agree with the right ones 439 of 440 times, with the British ones
  327 of 440.
- The American patterns carry permissive notices that `.claude/rules/licences.md` does not
  list: `hyph-en-us.tex` is word for word `FSFAP-no-warranty-disclaimer`; `hyphen.tex` asks
  only that a changed copy be renamed.

## Proposal

- **D-149 is amended, not replaced.** No word list of the vocabulary, in any language: the
  document's own spelling stays the first evidence, and German stays exactly as it is.
- **One English resource: TeX's American hyphenation patterns** (`hyph-en-us.tex`, 34 KB,
  4 938 patterns, unchanged since 1990), shipped unmodified with its notice beside it, read by a
  small pattern matcher in `textprep` (no new dependency).
- **Where it acts: only as a veto on rule 6.** When no earlier rule decided and the break is
  not a hyphenation point of the joined word, the hyphen is kept (the reason says so). The
  patterns never join a word that a rule keeps.
- **When it acts: only on a document set with these patterns.** The veto is on when the
  document's own spelling-settled joins mostly fall on pattern points (a threshold such as 95%
  of at least 20 such joins, fixed by measurement in the build), and off otherwise, so a PDF
  hyphenated by Word, InDesign or British patterns reads as today.
- **#1336** ("burn-\nin period") is settled by the veto: "burnin" has no break after "burn".
- **Not proposed:** misaki's lexicon (net +2, entries of unstated origin), Hunspell en_US and
  SCOWL (no SPDX id; net +2 on an old copy), wordfreq (CC BY-SA), any German resource, and any
  resource for abbreviations, units, acronyms, citations or sentence starts.

## If the licence is refused

Stay dictionary-free (D-149 kept as it stands). #1336 then gets either a dictionary-free rule
(a few particles such as "in", "up", "out", "off" before a following word, a list like
`SECOND_WORDS`) or a doubt for the optional AI chooser (ADR 0002): keep or join is a reading
the meaning of the sentence decides, and only users who turn the chooser on would get it.

## Considered options

- **Stay dictionary-free (D-149 as is).** 0 bytes, no licence question; keeps 7 English misses
  and #1336.
- **A word list as a fallback or before the look rules** (misaki, Hunspell en_US, web2): net
  −1 to +2 on the corpus; every list misses names and rare terms, whose parts it knows.
- **Patterns for every hyphen, not only rule 6:** rejected; patterns say where a typesetter may
  break, not whether a hyphen belongs to the word, and the document's spelling is better
  evidence where it exists.
- **British (MIT) patterns, which pass the gate as written:** rejected; on American-hyphenated
  papers they break 29 of 495.
- **A doubt for every rule-6 join:** about 135 per 100 pages, nearly all plain split words, and
  no help with the chooser off.

## Consequences

- A licence outside the present list enters the gate (FSFAP-no-warranty-disclaimer, or
  Knuth-CTAN-style for `hyphen.tex`). Only Colin changes `.claude/rules/licences.md`.
- `line-end-hyphens-en.toml` would list 3 misses instead of 7; the regression case
  `four-digit-count-before-an-irregular-plural-split-at-a-line-end-hyphen` ("wo-\nmen", a split
  no TeX-set paper prints) is ruled again.
- The step's reading depends on a file that knows only American English breaks. A document
  whose joins do not fit it reads as today.
- No corpus paper is hyphenated by anything but TeX's American patterns, so the per-document
  switch is unmeasured on other typesetters until such a paper (with a licence that passes the
  gate) is added.

## Follow-up issues a build would need (each `risk:high`)

1. **licences: allow `FSFAP-no-warranty-disclaimer`** (or rule on `hyphen.tex`'s notice) in
   `.claude/rules/licences.md`. Colin's to merge.
2. **textprep: an English line-end hyphen is kept where TeX's American patterns forbid the
   break and the document was set with them** (closes #1336): the pattern file and its row in
   `THIRD_PARTY_LICENSES.md`, the matcher, the per-document switch, the truth file's misses,
   the regression case above, and the corpus comparison.
3. **corpus: an English paper hyphenated by something other than TeX's American patterns**, to
   measure the switch (a text under a licence the gate allows).
