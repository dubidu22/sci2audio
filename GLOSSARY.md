# sci2audio

A local app that turns a scientific text into a faithful audiobook: the printed text is kept, and every change made for listening is a marked, explained edit.

## Language

### Text preparation

**Listening script**:
The text as it will be spoken, after the accepted edits.
_Avoid_: spoken version, rewritten text

**Text step**:
One rule set (citations, numbers, units, abbreviations ...) that looks at the printed text and proposes edits; it never changes the text itself.
_Avoid_: rule, filter, pass

**Edit**:
A proposed change to one span of a block (remove, replace, pause, ask), with its reason and category.
_Avoid_: change, rewrite, fix

**Reading**:
What the built-in text steps say for a span of printed text in one language: the span, the words spoken and the category of the step that reads it.
_Avoid_: prediction, interpretation

**Unread span**:
A span of printed text a built-in text step removes, so a second run no longer sees it.
_Avoid_: removal, gap, cut

**Second run**:
The text steps run again over the listening script as if it were printed; a reading is stable when the second run speaks the same words.
_Avoid_: idempotency run, re-run

**Edition signal**:
A bracketed pair of years, the later more than a year after the first ("(1988/2019)"), that shows a document cites two editions of a work; only then is a bare pair of pages ("(153/150)") a page reference (D-812).
_Avoid_: reprint marker, edition hint

**Stress text**:
A made-up text written to exercise one family of hard reading shapes, listened to in order to find bad readings; it is neither a sample of the corpus nor checked against a golden file.
_Avoid_: test text, torture text, stress test

### Making the audiobook

**Working folder**:
The job's own folder, holding the chunk cache and the records.
_Avoid_: work dir, temp folder, cache folder

**Chapter record**:
What the working folder notes about the chapters made and the files put in place (`chapters.json`).
_Avoid_: manifest, state file

**Made-with**:
The settings, voice, output and book details a project's chapters were made with, kept in the chapter record.
_Avoid_: settings record, made record

**Taken as it is**:
A chapter of an earlier run that this run does not speak again, because its number, files and fingerprint match.
_Avoid_: cached chapter, skipped chapter
