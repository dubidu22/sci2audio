# sci2audio

A local app that turns a scientific text into a faithful audiobook: the printed text is kept, and every change made for listening is a marked, explained edit.

## Language

### Layout

**Running text**:
The rows of a page the paragraph builder joins into paragraphs: neither furniture nor a figure's text.
_Avoid_: prose rows, body rows

**Figure text**:
A figure's labels, ticks and caption rows, read with the figure and never joined with running text; which rows they are is decided once, before any row is joined (`layout.figure_text`, #1548).
_Avoid_: figure rows, figure lines

**Gutter figure**:
A figure printed in a wide gutter and read as a column of its own between the two columns of text beside it, with the rows right after it as its labels and caption (#873, #938).
_Avoid_: middle figure, gutter float

**Column-top figure**:
A figure that opens its column, with the rows lying on it read right after it as blocks of their own, never in the paragraph of the column before (#932).
_Avoid_: top figure, header figure

**Page marker**:
A place in an EPUB's text where the file says a page of the printed edition starts, with that page's label as printed ("xii", "47"). Recorded beside the text, never in it.
_Avoid_: page break, page anchor

**Label**:
A row of a gutter figure's text read into the figure's block: on the figure or close by it (#932, #945); the rows on a column-top figure are column-top labels and stay blocks of their own.
_Avoid_: annotation, figure caption

**Tick row**:
A row of two or more pieces, each a gutter's width or more from the next: a plot's ticks, never a sentence's line (#933, #1044).
_Avoid_: axis row, tick line

**Contingent run**:
A gutter figure's rows after a row that ends no sentence: they are its text only if the first of them, read as any other row, would set no paragraph aside, which the paragraph builder answers when it reaches them; ticks under the figure are its text whatever the answer (#958, #1044).
_Avoid_: pending run, late run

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

**Doubt**:
A spot a text step reports beside its edits because its reading hangs on what the sentence means: a span of the printed text, a question and options, with the option the rule takes by itself; the step's own decision stands unless an option is chosen (#1645).
_Avoid_: ask, ambiguity, alternative reading

**Option**:
One of the two to four readings a doubt offers, each with a label the rule wrote; nobody but the rule writes one (#1645).
_Avoid_: candidate, alternative, proposal

**Chooser**:
The part of `app` that, when the user has turned it on, has a doubt answered with one of its options, "none" or "unsure" within the document's spending limit and runs the text steps again with the chosen options; it writes no text and is no text step (#1645).
_Avoid_: AI step, ai-chooser, checker, rewriter

**Decider**:
What answers the chooser's questions, behind a small interface: the Claude client in the program, a fake in every test (#1645).
_Avoid_: model, client, LLM

**Key store**:
Where the API key a person gives in Settings is kept: the operating system's keychain, behind a small interface in `app`; the decider takes the key from `ANTHROPIC_API_KEY` first and from the key store second, and only while the chooser is on (#1689).
_Avoid_: credentials file, secret, password store

**Stored answer**:
A decider's answer to one doubt, kept in the document's work folder under a key of the model, the sentences sent, the question and the options, and replayed so that a later run reads the same without a request (#1645).
_Avoid_: cache, memo, saved choice

**Reading**:
What the built-in text steps say for a span of printed text in one language: the span, the words spoken and the category of the step that reads it.
_Avoid_: prediction, interpretation

**Unread span**:
A span of printed text a built-in text step removes, so a second run no longer sees it.
_Avoid_: removal, gap, cut

**Footnote hint**:
The words spoken before a note's text ("Footnote 1.", "Fußnote 1."): the replacement that opens the note's block, told from the note's text by its span, never by its words, and always a sentence of its own (#2305). A job may word it itself, with `{number}` for the note's mark ("Note {number}." reads "Note 1.", and "Note." for a mark no voice reads); `StepContext.footnote_hint` carries it, `footnote_hint_problem` checks it, and no step reads it again where a note already starts with it (#2332). An empty hint speaks none: the note's printed mark is only left out, and the note is still read after its mark's sentence (#2333). The user's own hints are a saved setting, `JobSettings.footnote_hints`, one text per language (English, German), kept only where it differs from the language's own; an audiobook is made, and added to, with the hints saved when it was first made (#2334), and the Listen page shows those words over the note's mark, whatever is saved since (#2335).
_Avoid_: footnote notice, footnote label (the printed mark)

**Skip silently**:
The third choice for a notice kind (formulas, tables and figures, code blocks) beside saying it is skipped and reading it as printed: its category stays on, its block-stage edits claim their blocks with the status skipped-silently, and the script reads nothing of those blocks, neither notice nor pause; a caption still reads at its printed place (#2327). A job's setting `skipped_silently` names the kinds, none of them also switched off, and the report lists each such item as left out (#2329). On the Listen page such an item stands in a box of its own that is no sentence: its name with the Shown beside button while the figures pane is visible, else what the pane would show; a click on it plays from the next sentence (#2328). When the voice, playing on, passes it, the page gives the **silent cue** chosen in Settings: the figures pane flashes once (#2340), a soft tone plays in the page while the Sounds switch is on (#2341), or none.
_Avoid_: mute, hide, switched off (which reads the item as printed)

**Second run**:
The text steps run again over the listening script as if it were printed; a reading is stable when the second run speaks the same words.
_Avoid_: idempotency run, re-run

**Hearing**:
One time a listener hears a term the paper defines in full: a use said in full, the definition with its bridge, or the long form written out in the text; counted in the order the chosen chapters are read, per chapter or over the audiobook (#1703).
_Avoid_: mention, occurrence, expansion

**Kept short**:
What becomes of a use of a defined term once its hearings in the scope reach the number the job allows: read as printed, with its own status in the report (#1703), or as the pronunciation list says it ("Bert", #1704).
_Avoid_: collapsed, decayed, abbreviated

**Loose definition**:
A bracket the acronyms step's strict match does not take as a definition but that may be one: the short form's letters come in order from the long form, some from inside a word ("Strafgesetzbuch (StGB)", "eXtensible Markup Language (XML)"), or the bracket holds more than the short form ("(SVM classifier)"). Read as printed, it is a doubt the chooser may settle; chosen a definition, it gets its bridge and no use is said in full (#1707).
_Avoid_: fuzzy match, partial definition

**Pronunciation list**:
The acronyms step's list per language (`textprep/data/<language>/acronyms.toml`, #1704): how a short form is said, never what it means. Its `[said]` table gives acronyms researchers say as words the spelling the voice says as one ("BERT" as "Bert"), wherever they are said short; its `[spelled]` table names forms the voice would say as ordinary words (WEIRD, SMART, AIM), which are said as a dotted form or in full where the paper defines them.
_Avoid_: acronym dictionary, glossary, meanings list

**Dotted form**:
A short form written with a dot between its letters ("W.E.I.R.D"), so the voice says its letters one by one; letter pace slows it like a spelled word (#1704).
_Avoid_: respelling with periods, initialism

**Personal abbreviation list**:
The listener's own `abbreviations.toml` in the settings folder. Each entry gives a language, a short form, its meaning and optionally how to pronounce the short form. sci2audio supplies no meanings (#347).

**Paper's glossary**:
The terms a paper defines, each with its long form as said and as printed, where it is first defined, and every use with what the listener hears there (`full`, `introduced`, `short`, `printed`, `not_read`); `glossary.json` in the working folder, written by the script job and replaced on every run (#1705). It also records matching terms from the listener's list with their source and no invented location (#347).
_Avoid_: acronym list, dictionary, abbreviation table

**Edition signal**:
A bracketed pair of years, the later more than a year after the first ("(1988/2019)"), that shows a document cites two editions of a work; only then is a bare pair of pages ("(153/150)") a page reference (D-812).
_Avoid_: reprint marker, edition hint

**Stress text**:
A made-up text written to exercise one family of hard reading shapes, listened to in order to find bad readings; it is neither a sample of the corpus nor checked against a golden file.
_Avoid_: test text, torture text, stress test

### Making the audiobook

**Saved settings**:
The person's choices kept between runs in the settings file (`settings.json`): every job setting but the chosen chapters and the plugin switch, which belong to one job.
_Avoid_: config, preferences, defaults

**Job settings**:
What one job is made with (`JobSettings`): the saved settings with the job's own choices laid over them (`job_settings`, #1556); a choice left out keeps its saved value, and the chapters and the plugin switch are the job's alone.
_Avoid_: merged settings, effective settings, options

**Record form**:
How a record writes the settings, each from one place (`app.settings`, #1556): the saved form (the settings file, its version first), the form of the report and the job record (without the subtitles and the folder, #1557) and the board form (every setting). The report form and the board form name the plugin switch only when it is off, and last; the saved form never names it.
_Avoid_: settings data, settings dict, serialisation

**Working folder**:
The job's own folder, holding the chunk cache and the records.
_Avoid_: work dir, temp folder, cache folder

**Chapter record**:
What the working folder notes about the chapters made and the files put in place (`chapters.json`).
_Avoid_: manifest, state file

**Made-with**:
The settings, voice, output and book details a project's chapters were made with, kept in the chapter record.
_Avoid_: settings record, made record

**Voice pack**:
One language's voice download (D-468), installed when every one of its files is in place; which packs are installed is answered by the voices stage alone (`installed_languages`, #1553).
_Avoid_: voice files (for one language), language pack, model pack

**Taken as it is**:
A chapter of an earlier run that this run does not speak again, because its number, files and fingerprint match.
_Avoid_: cached chapter, skipped chapter

**Audiobook state**:
What a document's audiobook is now, judged from what was seen on disk: none, growing, finished and whole, finished with some chapters' files gone and the rest playing (#1296), finished with files gone, recorded but nothing plays, or record unreadable.
_Avoid_: audio status, has audio, partly

**Vouched file**:
A file a record names with a size and SHA-256, found at that size and hash.
_Avoid_: verified file, valid file, existing file

**Candidate folder**:
A folder the audiobook may be in, in lookup order: the folder the web's record names, the project's own folders newest first, the saved output folder, the default; for an audiobook the command line made, only the folder given.
_Avoid_: search path, output folders

**Lost folder**:
The folder an audiobook was made in, while nothing of the book plays because that folder is not found (moved, renamed or deleted, a file in its place, its drive not connected, a name that is not text) or can't be read (the system refuses to list or enter it, or a folder above it).
_Avoid_: missing folder, moved folder, gone folder

**Audiobook stamp**:
The identity a listening position or capture is kept with: the book's key from its chapter record and the sci2audio version that made it (#2348; the running one while a command-line run grows the book), or the read-along file's hash for a book without a chapter record. A book made again by another version gets a new key. Legacy stamps, under which a kept position is still the book's: today's key of the settings alone (a book with no recorded version keeps it as its own key), then the key it had before chapters could be added.
_Avoid_: audiobook id, book hash, version

**Regenerate**:
Making an audiobook again in place with the running version and the settings it was made with, replacing its files (#2349) and keeping the listening position at its sentence (#2350). It makes the chapters the book was made with, wherever the running version finds them, or nothing (#2396). Changing settings is an ordinary Make, and Replace makes the book with the job's settings.
_Avoid_: remake, rebuild, refresh, update

**Replaced file**:
A file of the audiobook a job makes again, under a name the new one does not use: the chapter has another number or title now, or the new settings make no such file. The chapter record keeps it until the new book is whole, then the job deletes it if it is still exactly as it was written and every chapter it holds is read anew (#2407). Of a book made before 1.5.0, which has no chapter record, they are the files `project.json` notes; nothing says which chapters those hold, so they go only when every chapter of the document is made, and otherwise stay and the person is told (#2451).
_Avoid_: stale file, orphan, leftover

**Figure mark**:
An extra chapter mark in a downloaded M4B at the chunk where the voice reaches a figure or table that has a printed caption label, titled `<label> · <chapter>` (joining items that share a chunk, leaving out chunk 0 where the chapter's own mark stands), written beside the plain file as `<book> (figures).m4b` or `<book> (partial, figures).m4b` (#2476).
_Avoid_: figure chapter, figure bookmark, picture mark

### Captures

**Capture**:
A mark, note, quote or card a listener makes at a printed sentence (ADR-008, #702).
_Avoid_: marker (v1.3's, which the captures replace), annotation, bookmark

**Card**:
A capture for later review: its front is the anchor's sentence as printed, its back the listener's own text (#702).
_Avoid_: flashcard, question

**Anchor**:
The printed sentence a capture holds: block, start, end and the text as printed; never a place in one audiobook, and never rewritten. For a pane item, its caption's first sentence the voice reads, together with its label when that sentence is only the label ("Fig. 2. The Elo ratings …"), else its own first read sentence (#2470).
_Avoid_: position, marker anchor

**Sentence**:
The chunks the page shows as one, named by its first chunk; a long sentence is read in several pieces (#480).
_Avoid_: utterance, chunk (one piece of a sentence)

**Sentence map**:
A document's sentences in one audiobook: which sentence each chunk is a piece of, the whole sentence of a chunk and its anchor.
_Avoid_: sentence starts, grouping

**Placement**:
Where a capture shows in an audiobook: found (at its sentence's first chunk), not read, not found, or no audiobook.
_Avoid_: location, capture state

**Capturing off**:
Why a document takes no captures, with the file named: v1.3 markers waiting, the carry-over unsaved, or a captures file that can't be read.
_Avoid_: captures broken, read-only captures

### Listening

**Figures pane**:
The area right of the text on the Listen page that fills while listening: each pane item the voice has reached, once, ordered by its latest show event at or before now, the newest first and large, earlier ones smaller below. It follows the audio on a rewind or a jump, scrolls apart from the text, and is a labelled region that never speaks by itself (#2297, spec #2294). Its Minimise button folds it to a thin bar labelled Figures, whose button brings it back; a document with nothing for it starts so (#2299). While it is visible, an item it draws leaves the text: its notice box keeps the spoken words and a Shown beside button, which brings the item to the top of the pane (#2300). A handle between it and the text sizes it, by a drag or the arrow keys, between 240 px and 60% of the window while the text keeps about 40ch (#2301). The Listen page opens with it beside the text at every desktop width, minimised under 1100 px until the listener chooses; the side panel stays closed until P and opens over it, from 1700 px beside it (#2302). How the listener left it, minimised or not and its width, is kept in a cookie for every document and the next start, and wins over the start under 1100 px; a document with nothing for it still opens minimised (#2317). When the text refers to an item again, the item comes back to the top, but not while the listener has scrolled the list (it waits until they are back at its top, an item is placed or they move), and an item they brought up with Shown beside stays on top over it (#2472).
_Avoid_: figure panel, sidebar, gallery

**Footnote strip**:
The area at the foot of the text column on the Listen page that shows the footnote of the sentence being read: the notes whose mark is in the last such sentence the voice has reached, together and in reading order, until the next note's sentence starts; a note whose mark was not found shows when the voice reaches it. A note left out on the Prepare page shows there too, "Not read" as in the text and never marked, with no hint spoken: with its mark's sentence, or, its mark not found, with the first sentence read after its printed place in its chapter, or the chapter's last one where nothing is read after it; not at all when that chapter does not play (#2313). A read note is marked while its hint or its text is read; before the first note one quiet line stands there. It stays in view while the text scrolls, follows the audio on a rewind or a jump, and is a labelled region that never speaks by itself (#2309, spec #2294). Its Minimise button folds it to a thin bar labelled Footnotes, which keeps the Skip footnotes switch and whose button brings it back; an audiobook with no note, read or left out, starts so (#2310). A handle between it and the text sizes it, by a drag or the Up and Down keys, between its head with two lines of note text and 40% of the window while the text above keeps 200 px; a fifth of the window by default (#2312). How the listener left it, minimised or not and its height, is kept in a cookie of its own for every document and the next start; an audiobook with no note still opens minimised (#2318). While it is shown, a note it draws leaves the text and only the note's small number stays at each of its marks, also in an audiobook made by an older version; a click on the number shows that note alone in the strip, playing nothing, until the strip's next group or a jump; minimised, the note shows in the text as before (#2311). The two arrows in its head show the group before or after the one shown, up to the group of the voice's place, and leave the audio where it is; the strip goes back to the voice's place when the next note's sentence starts, or on a rewind or a jump (#2314).
_Avoid_: footnote panel, footnote bar, notes pane

**Skip footnotes**:
A switch on the Listen page, in the footnote strip's head, and its key S, also in Focus listening: off by default, with it on the player lets the voice say each note's hint and goes on after the note's text, moving from the hint's end to the end of the note's last chunk, so the pause after the note stays and no sentence of the note's text is marked; a chunk that reads the hint and the note's first sentence together is played. A click on a sentence of a note in the text plays that note and returns, as **Play this footnote** does. It changes only what the page plays: the audiobook's files, and an exported MP3 or M4B, read every note in full (#2307, spec #2294 decision 11). Its state is kept in a cookie for every document and the next start, and with it on the sentence keys and the dock's previous and next buttons step over a note's text: from the hint to the first sentence after the note, and back (#2308, decision 12). With the sentence announcements of the Settings page on, a note's number and text are told to screen readers as the player moves past it (#2316, decision 25).
_Avoid_: hide footnotes, mute notes, footnote text off (the Prepare page's switch, which leaves the notes out of the audio)

**Play this footnote**:
A button beside each read note in the footnote strip, only while Skip footnotes is on: the voice reads that note's text, not its hint, then goes back to the listener's place and plays on, also from a pause. With the strip minimised, a click on a sentence of a note in the text does the same. Any move by the listener while the note plays (the timeline, a sentence key, a click on a sentence, a chapter) cancels the return; another note asked for meanwhile does not (#2315, spec #2294 decision 12).
_Avoid_: preview, footnote playback

**Show event**:
An instruction to the Listen page's figures pane: show this figure, table, formula or code block from this time on the book's timeline, with the chunk a click plays from and a reason: `placed` where the voice reaches the item in the reading order (#2295), `referenced` where the text refers to an item already shown, by its printed label or an EPUB link (#2472).
_Avoid_: figure cue, pane event, figure timestamp

**Pane item**:
A figure, table, formula or code block as the figures pane shows it, keyed by its block index as the show events name it: its name (its caption's label as printed, else a formula's number, else its kind's word), its caption, and what its notice box shows (its images, its printed text or its code), whether it was read as its notice or as printed (#2296). An EPUB's formula of one line is drawn from the MathML the book holds, rebuilt from allow-lists, in the item and in its boxes in the text, its printed text folded away (#2474), and a Markdown file's display formula typed as TeX is drawn the same way by KaTeX, which ships with the app, its TeX folded away; TeX that KaTeX cannot draw stays as it is (#2475). Its name and pictures are one button that plays from its place, as a click on a sentence does (#2298). Its Enlarge button beside it shows the item large over the window while the voice goes on (#2303). Its Capture button, where the voice reads some text of it, opens a menu that captures it as Note, Quote, Card or Mark at its anchor, and the item shows the flags of its captures (#2470).
_Avoid_: pane entry, figure card
