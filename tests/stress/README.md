# Stress texts

A **stress text** is a made-up plain-text paper section written to exercise one family of hard reading shapes, for listening exploration (#1443). It is neither a corpus sample (no truth file, not read by the conformance suite) nor a golden file: no test checks how it is read. A bad reading heard in one becomes an issue of its own, and that issue's fix adds the regression case.

## Files

- `<lang>-<nn>-<family>.txt`: the text, 300 to 600 words, written for sci2audio and stored byte for byte as written. Each paragraph is one line, so a line end exercises nothing by accident; only the families about line ends and plain-text layout (02, 17) wrap their lines by hand. The family number is the same in every language.
- `<lang>-<nn>-<family>.expect.md`: the spots to listen for, one table row each:
  - **Printed**: the shape exactly as it stands in the text; `\n` marks a line end, `\|` a bar.
  - **Expected reading**: how it should be spoken.
  - **Status**: `handled: <step>` (a built-in step reads it), `open: #N` (an issue says it reads badly), `undecided: #N` (no ruling yet on how it reads; nothing is guessed) or `new` (it read badly when the text was written and no issue names it yet).
- `LICENSES.md`: one row per text.

`tests/unit/test_stress_texts.py` checks that every text has its sidecar and its licence row, that its length stays in range, and that every printed shape in a sidecar is still in its text.

## Listening to one

```bash
uv run sci2audio script tests/stress/en-03-numeric-citations.txt -o /tmp/stress
uv run sci2audio convert tests/stress/en-03-numeric-citations.txt -o /tmp/stress
uv run sci2audio listen tests/stress/en-03-numeric-citations.txt -o /tmp/stress
```

`script` writes what the voice would say and the report of every edit, without a voice. `convert` makes the audiobook, and `listen` opens it in the read-along player, where next and previous step by sentence and a capture marks a sentence that read badly. Keep the sidecar open beside it.

| Nr | Family |
|---|---|
| 01 | character residue (text copied out of a PDF viewer) |
| 02 | line-end hyphens and hard wraps |
| 03 | numeric citations |
| 04 | author-year citations |
| 05 | URLs, DOIs, arXiv ids, e-mail |
| 06 | abbreviations |
| 07 | English numbers |
| 08 | German numbers, dates and times |
| 09 | powers, ratios, fractions |
| 10 | Roman numerals |
| 11 | units, magnitudes, symbols |
| 12 | statistics |
| 13 | logic arrows and maths signs in prose |
| 14 | slash between words |
| 15 | footnote and affiliation marks |
| 16 | sentence boundaries |
| 17 | code, tables and lone symbols |
| 18 | stacked: families meeting in one sentence |

Acronyms and homographs have no file: the voice reads them, by design (D-54).
