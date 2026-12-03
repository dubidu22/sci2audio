## One-paragraph summary

The extraction stage (`src/sci2audio/extraction/`) is the first stage of the pipeline. It turns a user's file (PDF, EPUB, Markdown or plain text) into a single `core.Content` object. It records everything the file holds, page by page: text lines made of styled runs, pictures, drawings, the bookmarks or table of contents, metadata, the stated language and the page labels. It makes no decisions about any of it (D-63, `extraction/__init__.py:1-8`). Reading order, headings and page furniture are left to the next stage, layout. PDFs are read with PDFium (`pypdfium2`) inside a separate child process that has memory and time limits (`isolate.py`, D-581). A PDF whose fonts give glyph numbers instead of letters is measured (`legibility.py`), and where possible its letters are recognised from the glyph shapes (`glyphs.py`, `letters.py`, D-789). Covers and picture crops are offered separately from `Content` (`cover.py`, D-313, #293). Any file that cannot be read raises `ExtractionError` with a message that starts with the file name and tells the user what to do.

## Why it exists (the problem it solves, in the user's terms)

You drop in a scientific paper or a book. Before anything can be spoken, sci2audio has to know what text is in the file and where it sits. File formats make this hard:

- A PDF has no paragraphs. It has characters placed at coordinates in a font. Columns, fractions, superscripts and accents stored apart from their letters can all scramble the words.
- Some files are hostile or broken: cut-off downloads, password or DRM protection, scanned pages with no text, or "zip bombs" and "PDF bombs" that ask for gigabytes of memory.
- Some PDFs hold only glyph numbers. "Das Buch" reads as `'DV %XFK` (docs/unreadable-pdf-text.md:6-7), and voicing that would give "13 minutes of nonsense on a three-page excerpt" (docs/unreadable-pdf-text.md:8-9).

Extraction gives every later stage one honest, uniform record of the file. A user gets either that record or a plain-language reason why it couldn't be made, and never a crash or a hang.

## How it works, step by step

1. **The app picks an extractor by file suffix.** `app/job.py:60` `EXTRACTORS` maps `.epub` to `extract_epub`, `.markdown` and `.md` to `extract_markdown`, `.pdf` to `extract_pdf` and `.txt` to `extract_text` (D-350). Any other suffix is refused before work starts by `check_readable` (`job.py:309`). `read_document` (`job.py:316`) calls the extractor, turns `ExtractionError` into `UnreadableFileError` and `ReadCancelled` into `JobCancelledError`, then hands the `Content` to `layout.build_document`.

2. **PDF: start a child process.** `extract_pdf` (`pdf.py:170`) calls `_isolated` (`pdf.py:251`), which calls `isolate.run` (`isolate.py:135`). The child is started with the "spawn" method, and at most `MAX_PDF_READERS = 2` children run at once (`pdf.py:159`). The child runs `_read_file` (`pdf.py:292`), which reads the bytes and calls `read_pdf`.

3. **PDF: check the file, then read every page.** `read_pdf` (`pdf.py:331`):
   - It opens the document under the global `_PDFIUM` lock.
   - `_check` (`pdf.py:363`) refuses a file that is cut short, that forbids text extraction, that has no pages, or that has more than `MAX_PAGES` pages.
   - `_pages` (`pdf.py:714`) loops over the pages and calls `isolate.report(f"page {n} of {total}")`. The parent passes that on as progress.
   - For each page, `_graphics` (`pdf.py:1560`) collects pictures and drawings, and `_lines` (`pdf.py:1022`) builds lines from characters.

4. **PDF: from characters to lines.**
   - `_chars` (`pdf.py:1158`) yields a `_Char` per glyph: its text, its style (font, size, bold, italic), its box, angle, baseline, and whether it is unmapped.
   - `_Line.accepts` (`pdf.py:922`) decides whether the next character continues the current line. It does not if the angle changes, if the character jumps back, if there is a gap of more than `LINE_GAP` em, or if the vertical overlap is below `SAME_LINE`.
   - `_Line._white` (`pdf.py:940`) decides whether a space that PDFium generated is kept. This is where the rules for fractions and sub- and superscripts live (`SPACE`, `SHIFT`, `FRACTION_BAR`).
   - `_accents_onto_letters` (`pdf.py:1089`) puts a lone accent line back onto its letter.
   - `_run_in` (`pdf.py:1061`) splits a "1) Hardware:" run-in heading off its paragraph.
   - `_text_line` (`pdf.py:1528`) groups characters of the same style into `TextRun`s.

5. **PDF: recognise letters if needed.** If `_Sourceless` (`pdf.py:1286`) saw any font with no Unicode source, `_with_letters` (`pdf.py:761`) asks `letters.recognise` for each font's glyph-to-letter map. It then re-reads those pages with the letters, and refuses any font whose pages are still unreadable by `legibility.measure`. This runs for at most `LETTER_ROUNDS = 2` extra rounds.

6. **PDF: metadata, outline, refusal of an empty file.** `_metadata` (`pdf.py:602`) collects title, author (kept whole), date and language. `_outline` (`pdf.py:618`) turns bookmarks into `OutlineEntry`s. If no page has any line, the file is refused as a scan (`pdf.py:355-359`, D-393).

7. **PDF: page labels in a second child.** Back in the parent, `_with_stated_labels` (`pdf.py:192`) starts another child for `read_pdf_labels` (`pdf.py:628`). If that child crashes, times out or reads a file whose SHA-256 has changed, the content is kept without labels.

8. **PDF: errors from the child.** `_stopped` (`pdf.py:303`) turns an `isolate.Stopped` (memory, time, or ended) into a user message.

9. **Plain text.** `read_text` (`text.py:341`):
   - `decode_text` (`text.py:250`) checks for an empty, too-large, PDF or binary file. It then decodes using the byte-order mark, else UTF-8, else Windows-1252 marked as guessed.
   - Line and paragraph limits are checked.
   - The text is split into paragraphs at blank lines, and white space is folded (`markup.fold`).
   - `document_tags` (`text.py:366`) tags each line `p`, `p, br`, `ul, li` or `ol, li`.
   - The result is one `Page`.

10. **Markdown.** `read_markdown` (`markdown.py:86`) decodes with the same `decode_text` and checks the limits on lines, marks and block size. It renders HTML with markdown-it-py using EPUB-style roles for notes and maths (`_parser`, `markdown.py:150`). `markup.PageReader` then reads that HTML into one page. YAML front matter fills `Metadata` (`_metadata`, `markdown.py:259`).

11. **EPUB.** `read_epub` (`epub.py:95`) works through these steps:
    - `_open` (`epub.py:169`) opens the zip and checks for DRM (`check_protection`, `epub.py:241`).
    - `package` (`epub.py:256`) reads `META-INF/container.xml` and then the OPF package file.
    - `pages` (`epub.py:270`) makes one `Page` per spine document. `PageReader` reads the XHTML, and an image in the spine becomes a picture-only page.
    - `resolve_links` (`markup.py:498`) turns link placeholders into `link:<id>` or `href:<as stored>`.
    - `outline` (`epub.py:311`) reads the navigation document, else the NCX.
    - `_metadata` (`epub.py:495`) reads the Dublin Core fields.

12. **Shared HTML reading.** `PageReader` (`markup.py:219`) is a subclass of a vendored copy of CPython 3.13.18's HTML parser (`htmlparser.py`, #175). Each block element (`_BLOCKS`, `markup.py:42`) becomes one `TextLine`. Each run carries the tags of the elements around it.

13. **After extraction (app's call).** `app/readability.py:43` `unreadable(content)` uses `extraction.legibility` to decide whether to stop or warn. `extract_pdf_cover` and `extract_epub_cover` supply the cover for output (`job.py:68` `COVERS`). `web/figures.py:43` uses `extract_pdf_regions` and `extract_epub_picture` for the player.

## Key concepts

- **"Extraction decides nothing" (D-63).** Extraction only records. It keeps items in the order the file stores them, which is only a hint. Headings, reading order and leaving things out are layout's job. Even unreadable text is only measured; the app decides whether to stop (`legibility.py:5-7`). Where it lives: `extraction/__init__.py:3-4`, `core/content.py:3-8`.
- **Content / Page / TextLine / TextRun.** This is the hand-over format, defined in `core/content.py`. A PDF page is a printed page. An EPUB page is one spine document. A text or Markdown file is one page. A line is a sequence of runs, and each run has a single style.
- **Tags.** `TextRun.tags` are hints taken from markup, such as `("p","sup","a","#fnref1","role:doc-noteref","link:p1-l5")`. Plain text gets fake HTML tags (`p`, `br`, `ul`, `li`) inferred from line shapes, so layout handles all formats the same way (`text.py:1-22`, `core/content.py:89-97`).
- **The child process (isolate).** PDFium is native code. One small file can make it allocate gigabytes, and a crash would kill the whole app. So each PDF read happens in a fresh process with a memory watch (every 20 ms), a 60 s limit per step, and a 30 s start allowance. A crash kills only the child. Where it lives: `isolate.py:1-34`.
- **Steps and progress.** The child reports "opening", "page N of M", "letters" and "outline". Each report restarts the step timer, and the parent turns page steps into a progress bar (#343). A cancel event kills the child at once (#344). Where it lives: `isolate.py:129`, `pdf.py:237-248`.
- **Glyph numbers / unmapped / recovered.** A font with no ToUnicode map and no `cmap` or `post` table gives glyph numbers as characters. `Page.unmapped` counts them, and `Page.recovered` counts those whose letters were recognised from their shapes. Where it lives: `pdf.py:1286-1306`, `core/content.py:164-175`.
- **Legibility.** There are three measures per page: the share of glyph numbers still unrecovered (over 50 %), rare letter pairs (5 % or more of at least 100 pairs, from 72 pairs such as "qe" or "vn"), and foreign letters (20 % or more of at least 50). Where it lives: `legibility.py:30-51`, `PageLegibility.unreadable` at `legibility.py:69`.
- **Stated language.** Extraction only normalises the language the file states (PDF `/Lang`, EPUB `dc:language`, Markdown `lang`). It does not detect a language. Detection (`guess_language`) is in `layout/language.py:47` (D-496). Where it lives: `language.py:22`.
- **Budget / limits against hostile files.** Every reader has hard caps: pages, characters, graphics, zip bytes, HTML items, tags, line length, nesting depth. Past a cap the file is refused with a "too large or damaged" message (D-394, D-579, D-777).
- **Cover and Region.** These are outside `Content` (D-313). `Cover` holds only JPEG or PNG bytes. `PictureFile` also allows GIF and WebP, never SVG (`cover.py:9-12`). A missing cover never stops a job.

## Module map

All 14 `.py` files in `src/sci2audio/extraction/` total 7,116 lines, plus one data file.

| Path | Lines | Role |
|---|---|---|
| `__init__.py` | 51 | Public API: 20 exported names (`__all__`) |
| `errors.py` | 12 | `ExtractionError` (file can't be read) and `ReadCancelled` (#344) |
| `language.py` | 31 | `stated_language`: normalises a stated language to a BCP 47 tag or "" |
| `legibility.py` | 109 | `legibility(content)`, `measure(page)`, `PageLegibility`, `RARE_PAIRS` |
| `cover.py` | 337 | `Cover`, `PictureFile`, image-header size checks, `first_frame`, a tiny PNG writer |
| `markdown.py` | 342 | Markdown to HTML (markdown-it-py) to `PageReader`; YAML front matter to `Metadata` |
| `glyphs.py` | 424 | A bounded TrueType reader of its own, and `draw` (glyph onto a 24×30 grid) |
| `letters.py` | 441 | `recognise`: matches drawn glyphs against reference fonts (Tinos, Arimo, Cousine, Caladea, Carlito) |
| `markup.py` | 520 | `PageReader` (HTML to lines and pictures), `Budget`, `Anchors`, `resolve_links`, `fold` |
| `epub.py` | 688 | Zip, container, OPF, spine, nav or NCX outline, DRM check, cover and picture lookup |
| `isolate.py` | 704 | Runs one function in a child process with memory, time and cancel control |
| `text.py` | 765 | Plain-text reading, shared `decode_text`, list, title and heading inference |
| `htmlparser.py` | 1049 | Vendored CPython 3.13.18 `html.parser` and `_markupbase` (PSF licence header) |
| `pdf.py` | 1643 | PDFium reading: checks, lines, graphics, outline, labels, cover, regions, letters |
| `data/letter-shapes.json.gz` | 244,189 bytes | Reference drawings: 20 styles × 216 letters on grid `[24, 30, -0.05, 1.05, 1.05, -0.3]` |

## Data shapes

- **`Content`** (`core/content.py:248`) has the fields `source: Source`, `pages: tuple[Page, ...]`, `metadata: Metadata`, `outline: tuple[OutlineEntry, ...]`. It checks that pages are numbered 1, 2, 3 and so on, that item ids are unique, and that outline levels are valid.
- **`Source`** (`:29`) has `name` (a bare file name, never a path), `format` (`SourceFormat`: `"pdf"`, `"epub"`, `"markdown"`, `"text"`), `sha256`, `encoding` (only for text and Markdown, for example `"utf-8"` or `"windows-1252"`) and `encoding_guessed`.
- **`Metadata`** (`:58`) has `title`, `authors: tuple[str,...]`, `date` (for example `"2024-03-01"`), `identifier` and `language`.
- **`Page`** (`:156`) has `number`, `lines`, `pictures`, `drawings`, `width`/`height` (points; `None` for EPUB, text and Markdown), `order` (item ids in stored order; empty for PDF), `unmapped`, `recovered` and `stated_label`.
- **`TextLine`** (`:117`) has `id` (for example `"p3-l12"`, or `"p3-l12b"` for the remainder after a run-in heading), `runs` and `box`.
- **`TextRun`** (`:86`) has `text`, `font`, `size`, `bold`, `italic`, `box` and `tags`.
- **`Picture`** (`:135`) has `id` (`"p2-i1"`), `box`, `alt` and `ref` (its path inside the EPUB). **`Drawing`** (`:148`) has `id` (`"p2-d4"`) and `box`.
- **`Box`** (`:69`) has `x0`, `y0`, `x1`, `y1` in points from the top left of the page as shown (crop box, turned by `/Rotate`, `pdf.py:6-7`).
- **`OutlineEntry`** (`:227`) has `title`, `level`, `page` and `item`.
- **Extraction-own types:**
  - `PageLegibility(number, characters, unmapped, pairs, rare, letters, foreign, recovered)` (`legibility.py:56`)
  - `Cover(data, media_type)` and `PictureFile(data, media_type)` (`cover.py:47,64`)
  - `Region(page, box, scale=3.0)` (`pdf.py:481`)
  - `isolate.Stopped(reason, step)`, where reason is `"memory"`, `"time"`, `"ended"` or `"cancelled"` (`isolate.py:77`)
  - `text.Decoded(text, encoding, guessed)` (`text.py:242`)
- **Child-to-parent pipe messages** (`isolate.py:309-325`) are tuples `("step", "page 3 of 400")`, `("log", LogRecord)`, `("done", result)` and `("raised", exception)`. Exit codes are `MEMORY_EXIT = 86` and `TIME_EXIT = 87`.

## Concrete examples

1. **Plain text paragraphs** (`tests/unit/test_extraction_text.py:42-52`). Input `b"Title\n\nFirst line\nsecond line\n\n\nNext paragraph\n"` gives:
   - `("Title", ("p",))`
   - `("First line", ("p",))`
   - `("second line", ("p", "br"))`
   - `("Next paragraph", ("p",))`

   The ids are `["p1-l1", "p1-l2", "p1-l3", "p1-l4"]` and width and height are `None`.
2. **Lists vs dates** (`test_extraction_text.py:493-498`). `"1. Introduction\n"` gives `[("p",)]`, because a lone number is not a list. `"3. Oktober 1990 war ein Feiertag, ..."` stays `[("p",), ("p", "br")]`. `"1. First point...\n2. Second point...\n4. not the third one\n"` gives `[("ol","li"), ("ol","li"), ("ol","li","br")]`.
3. **Glyph-number text** (`test_extraction_legibility.py:37-70`). German `"Das Buch wurde ..."` is read as `"'DV %XFK ZXUGH"`, and English `"The book was ..."` as `"7KH ERRN ZDV"`. That page is `unreadable`, while the same text with its Unicode map gives `(unmapped, rare, foreign) == (0, 0, 0)`.
4. **Run-in heading split** (`test_extraction_pdf.py:96-100`). A bold `"1) Hardware:"` followed by regular `"The board runs at 3 V."` becomes two lines with texts `("1) Hardware:", "The board runs at 3 V.")` on one baseline.
5. **Accent stored apart** (`test_extraction_pdf.py:953-961`). `"Ana Marasovic, Swabha"` with an acute stored separately gives `["Ana Marasović, Swabha"]`.
6. **Fraction bar keeps a space** (`test_extraction_pdf.py:290-298`). `("1", "h", 0.2, 0.4, "so B = 1 h then more", 7)` keeps the space, but with no bar `(…, None, "so B = 1h then more", 7)` there is none (#202, D-575).
7. **Language normalisation** (`test_extraction_language.py:28-56`):
   - `"en_US"` becomes `"en-US"`
   - `"und"` becomes `""`
   - `"ger"` becomes `"de"`
   - `"GER-DE"` becomes `"de-DE"`
   - `"fra"` stays `"fra"`
   - `"German"` becomes `""`
8. **Markdown front matter** (`test_extraction_markdown.py:341-353`). `title: 'A Title: With Colon'`, two authors, `date: 2024-03-01T10:00:00Z`, `lang: de-CH`, `doi: 10.1/x` give `Metadata(title="A Title: With Colon", authors=("A. One","B. Two"), date="2024-03-01", identifier="10.1/x", language="de-CH")`. The only text line left is `"Heading"`.
9. **Broken-text messages** (`test_extraction_text.py:165-183`):
   - `b""` gives `"notes.txt: the file is empty"`
   - `b"%PDF-1.7..."` gives `"this is a PDF, not a text file; open it with the .pdf"`
   - a PNG header gives `"not a text file"`

## Numbers

- **Source size:** 14 Python files, 7,116 lines (`grep -c "" src/sci2audio/extraction/*.py`). The largest is `pdf.py` at 1,643 lines. The vendored `htmlparser.py` (1,049 lines) is excluded from ruff and mutation testing (`pyproject.toml:155,179`).
- **Public API:** 20 names in `__all__` (`__init__.py:30-51`).
- **`ExtractionError(` occurrences:** 49 across the stage: epub 19, pdf 14, text 9, markdown 6, and the class definition 1 (grep `-c`).
- **Tests:** 18 `tests/unit/test_extraction_*.py` files, 11,298 lines, 627 top-level `def test_` functions (grep per file, summed). That counts functions, not parametrised cases. The largest are `test_extraction_text.py` (142) and `test_extraction_epub.py` (91).
- **Corpus:** 8 PDF papers in `tests/corpus/papers/` and 1 EPUB (`wells-the-time-machine.epub`), plus markdown and text samples (`ls tests/corpus`).
- **Reference letters:** 20 styles (5 families × 4 styles), 216 letters each (read from the gz file with python).
- **Rare letter pairs:** 72 (counted in `legibility.py:46-50`).
- **History:** 53 commits touch `src/sci2audio/extraction` (`git log --oneline -- …| wc -l`), from 2026-11-10 to 2026-12-01.
- **Key limits:**

| Limit | Value | Where |
|---|---|---|
| `MAX_PAGES` | 10,000 | `pdf.py:147` |
| `MAX_PAGE_CHARS` | 100,000 | `pdf.py:148` |
| `MAX_CHARS` | 10,000,000 | `pdf.py:149` |
| `MAX_PAGE_GRAPHICS` / `MAX_GRAPHICS` | 10,000 / 50,000 | `pdf.py:154-155` |
| `MAX_MEMORY` | 1 GiB | `pdf.py:157` |
| `STEP_SECONDS` | 60 | `pdf.py:158` |
| `START_SECONDS` | 30 | `isolate.py:60` |
| `MAX_TEXT` | 64 MB | `text.py:46` |
| `MAX_LINES` (text / Markdown) | 500,000 / 250,000 | `text.py:50`, `markdown.py:66` |
| EPUB `MAX_TOTAL` | 512 MB | `epub.py:66` |
| `MAX_ITEMS` | 1,000,000 | `markup.py:27` |
| `MAX_MARKUP` | 2,000,000 | `markup.py:32` |

- **Timing:** a 28-page paper reads in 1.26 s through the child on macOS arm64 versus 1.07 s in-process, with a child peak of 61 MB (`docs/baseline.md:127-147`, nightly 2026-12-01).

## Design decisions and their reasons

- **D-63, extraction decides nothing.** Every judgement lives in layout or in the app. This keeps extraction simple and testable. Unreadable pages are measured but not acted on (`legibility.py:5-7`). Enforced by import-linter's layers contract, which names D-46 and D-63 (`pyproject.toml:232-240`).
- **D-65, one global lock.** "PDFium crashes when two threads call it at once, even for different files." So `_PDFIUM` is the stage's only global state (`pdf.py:9-11`).
- **D-581, #185, #28: the child process.** PDFium decodes before our limits can count anything, so memory and time limits must be imposed from outside. There is no reading without a child: if the child can't start, the read fails (`pdf.py:269`).
- **D-628, Ctrl-C.** SIGINT is held while the child starts, and the child ignores it, so only the parent's cancel ends it (`isolate.py:256-277`).
- **#1442, traps.** In the labels child only, `leave_on_trap` makes a PDFium trap exit quietly instead of showing "Python quit unexpectedly" on macOS (`isolate.py:403-411`).
- **#41, page labels in a second child.** PDFium aborts on some label tables, and "a crash or time-out there costs only the labels, never the file" (`pdf.py:22-24`).
- **D-393 to D-398, PDF refusals:**
  - no text means a scan (D-393)
  - hostile size limits (D-394)
  - cut-short detection via `%%EOF` and the object search (D-395, #188)
  - owner forbids extraction (D-396)
  - DRM or certificate (D-397)
  - a page that can't load fails the whole file, named (D-398)
- **D-762, narrowed font rule.** Only TrueType or OpenType fonts without `cmap` or `post` count as unmapped. TeX math fonts and matplotlib Type 3 fonts set correct text in 4 of the 8 corpus papers (docs/unreadable-pdf-text.md:36-40).
- **D-789, #618, letter recognition.** Matching against metric-twin open fonts, with no OCR. The thresholds were measured (docs/unreadable-pdf-text.md:143-171) and recorded in `docs/decisions.md:21`.
- **D-772.** The app only stops or warns on PDFs (docs/unreadable-pdf-text.md:198-200).
- **D-305, standard library for EPUB.** XML that declares an entity is refused (`_xml`, `epub.py:333`).
- **#175, D-777, vendored HTML parser.** Broken markup reads the same on every Python version (`htmlparser.py:1-3`).
- **D-340, D-341, Markdown via the EPUB reader.** Markdown goes through HTML and the EPUB page reader, and notes and maths get EPUB roles, so layout sees one shape.
- **D-345 to D-347, encoding.** Byte-order mark, then UTF-8, then WHATWG Windows-1252 marked as guessed; clear messages for broken files.
- **D-313, covers apart from `Content`.** A missing cover never stops a job. D-579 adds pixel limits from the image header, because ffmpeg decodes whole frames.
- **#237, D-513 to D-515, stated language.** All extractors use the same `stated_language` rule.
- **D-267, D-268, D-311, outlines.** The outline is capped at 15 levels, and a damaged outline never fails the file.
- **#466, #570, #812, #827, #893 and others, plain-text structure.** Plain-text structure inference has grown through many issues (see the docstrings of `_title` and `_reference`).

## Diagram ideas

1. **Format dispatch and the hand-over.**
   - Nodes: `.pdf`, `.epub`, `.md/.markdown`, `.txt`, `extract_pdf`, `extract_epub`, `extract_markdown`, `extract_text`, `decode_text`, `markdown-it HTML`, `PageReader (markup.py)`, `Content`, `layout.build_document`.
   - Arrows:
     - `.txt` → `extract_text` → `decode_text` → `Content`
     - `.md` → `extract_markdown` → `decode_text` → `markdown-it HTML` → `PageReader` → `Content`
     - `.epub` → `extract_epub` → `PageReader` (per spine doc) → `Content`
     - `.pdf` → `extract_pdf` → `Content`
     - `Content` → `layout`
   - Side arrows: `.pdf`/`.epub` → `Cover` → output; `Content` → `legibility` → `app.readability` (stop or warn).
2. **The PDF child-process sequence.**
   - Lanes: Parent (`extract_pdf`, `isolate.run`, `_wait`) and Child (`_child`, `_watch` thread, `read_pdf`).
   - Messages:
     - spawn
     - child → `("step","opening")`
     - child → `("step","page 1 of N")` … then parent → `pages(n,N)` progress
     - child → `("step","letters")`, `("step","outline")`
     - child → `("done", Content)`
     - parent starts a second child `_labels_of_file` → `("done", labels)` → `replace(page, stated_label=…)`
   - Failure branches: the watch sees memory over 1 GiB → exit 86 → `Stopped("memory")` → "too large or damaged". A step over 60 s → parent kills → `Stopped("time","page 7 of 400")` → "reading page 7 took more than 60 seconds". Cancel set → kill → `ReadCancelled`.
3. **Characters to lines inside one PDF page.**
   - Nodes: PDFium char i → `_char_text`/`_Sourceless.key` → `_Char` → `_Line.accepts?`
   - The no-branch leads to a new `_Line`, the yes-branch to `_Line.add`, which uses `_white` and `_across_bar` to decide on a space.
   - Then all lines → `_accents_onto_letters` → `_text_line` (runs by style) → `_run_in` split → `TextLine` ids `p{n}-l{i}`.
4. **Unreadable-font pipeline.**
   - Nodes: font with map error → `_names_no_glyph` (no cmap or post?) → `Page.unmapped++` and `Usage` (counts, widths, words) → after the last page `letters.recognise`.
   - `recognise` runs: identity check (widths match `hmtx`, at least 3 widths) → nearest style (one of 20) → per-glyph nearest letter (distance at most 0.35) → close calls via `COMMON_WORDS` → accept if at least 95 % of occurrences are recognised and the mean is at most 0.2.
   - Then `_read_again` → `measure().unreadable?` Yes means refuse the font and keep the first read (at most 2 rounds); no means `Page.recovered`.
   - Finally `legibility` → `app.readability.unreadable`: stop if unreadable pages hold more than half the characters, else warn.

## Surprising or easy-to-misunderstand things

- **There is no HTML input format.** HTML is read only inside EPUB chapters and as raw HTML in Markdown. `EXTRACTORS` has no `.html` entry (`job.py:60-66`), and `SourceFormat` has no HTML value (`core/content.py:19-25`).
- **Extraction does not detect language.** It only normalises what the file states. The text-based guess is in `layout/language.py:47` (`guess_language`, D-496).
- **`read_pdf` has no safety limits on its own.** Only `extract_pdf`, `extract_pdf_cover` and `extract_pdf_regions` run in the child. `read_pdf` "reads bytes in this process, without those limits: it is the child's own work" (`pdf.py:20`). Tests call `read_pdf` directly.
- **Page labels are never part of `read_pdf`.** They are added afterwards from a second child, and silently dropped on any problem (`pdf.py:192-219`).
- **The limits are copied into the child.** They are sent as a dict and applied with `globals().update(limits)` (`pdf.py:262, 276-289, 294`), so a test that lowers a limit in the parent lowers it in the child too.
- **The memory limit works differently per system.** Linux uses `RLIMIT_AS` at 2× the limit, Windows uses a job object, and macOS has only the 20 ms watch (`isolate.py:543-551`, docs/baseline.md:149-170).
- **A space PDFium inserts is not trusted.** `_GENERATED` spaces are kept only where real white space stands, because of TeX sub- and superscripts and fractions (`pdf.py:72-87`). This is why "1/2" set as stacked digits reads "1 2", not "12".
- **Soft hyphens and line-end hyphens are kept as printed.** Joining hyphenated words is a text step (TP-02), not extraction (`pdf.py:134`, `text.py` test at :84).
- **`unmapped` may exceed `characters` on pages built later.** `core.Page` checks only that `unmapped` is not negative, because later stages build partial pages (#574, `core/content.py:168-171`).
- **A monospaced font (Courier New) is never recognised.** Equal widths can't prove the codes are glyph numbers (docs/unreadable-pdf-text.md:82-85).
- **The PDF `Author` entry is kept whole.** It is never split, because "Last, First" makes any split a guess (`pdf.py:604-606`). EPUB and Markdown give separate authors.
- **An unclosed `<!--` in Markdown hides the rest of the file on purpose.** GitHub and browsers do the same (`markdown.py:24-28`). Uncited footnotes are dropped too.
- **The plain-text "structure" is a large set of heuristics.** It covers titles, dates, German ordinals, reference-entry shapes (APA, Chicago, Vancouver), and Roman-numeral part headings, in about 500 of `text.py`'s 765 lines. It is the most rule-dense code in the stage, despite "plain text" sounding trivial.
- **SVG is never served as a picture.** "Served from the app's own address, its script would run there" (`cover.py:10-11`).
