## One-paragraph summary

The extraction stage (`src/sci2audio/extraction/`) is the first stage of the pipeline. It turns a user's file (PDF, EPUB, Markdown or plain text) into one `core.Content` object. It records what the file holds, page by page: text lines made of styled runs, pictures, drawings, the bookmarks or table of contents, metadata, the language the file states and, for a PDF, the page labels. It makes no decisions about any of it (D-63, `extraction/__init__.py:1-8`). Reading order, headings and page furniture are left to the next stage, layout. PDFs are read with PDFium (`pypdfium2`) in a separate child process that has a memory limit and a time limit per step (`isolate.py`, D-581). A PDF whose fonts give glyph numbers instead of letters is measured (`legibility.py`). Where possible, its letters are recognised from the glyph shapes (`glyphs.py`, `letters.py`, D-789). The book cover (`extract_pdf_cover`, `extract_epub_cover`, D-313) and the pictures for the player (PDF regions, EPUB pictures, #293) are offered apart from `Content`. A file that cannot be read raises `ExtractionError`, with a message that starts with the file name and, in most cases, tells the user what to do. A read the user cancels raises `ReadCancelled` instead.

## Why it exists (the problem it solves, in the user's terms)

You drop in a scientific paper or a book. Before anything can be spoken, sci2audio has to know what text is in the file and where it sits. File formats make this hard:

- A PDF has no paragraphs. It has characters placed at coordinates in a font. Columns, fractions, superscripts and accents stored apart from their letters can all scramble the words.
- Some files are hostile or broken: cut-off downloads, password or DRM protection, scanned pages with no text, or small files built to make a reader use gigabytes of memory ("a 1 MB file can ask it for gigabytes", `isolate.py:3-4`).
- Some PDFs hold only glyph numbers. "Das Buch" reads as `'DV %XFK` (docs/unreadable-pdf-text.md:6-7). Voicing that is "13 minutes of nonsense on a three-page excerpt" (docs/unreadable-pdf-text.md:8-9).

Extraction gives every later stage one honest, uniform record of the file. The user gets either that record or a plain-language reason why it could not be made, never a crash or a hang.

## How it works, step by step

1. **The app picks an extractor by file suffix.** `EXTRACTORS` (`app/job.py:60`) maps `.epub` to `extract_epub`, `.markdown` and `.md` to `extract_markdown`, `.pdf` to `extract_pdf` and `.txt` to `extract_text` (D-350). Before any work starts, `check_readable` (`job.py:309`) refuses any other suffix with `UnsupportedFileError`. `read_document` (`job.py:316`) then:
   - calls the extractor (a PDF also gets the `pages` progress callback and the `cancel` event);
   - turns `ReadCancelled` into `JobCancelledError`;
   - turns `ExtractionError` into `UnreadableFileError`;
   - turns an `OSError` into `UnreadableFileError` with "cannot be opened";
   - hands the `Content` to `layout.build_document`.

2. **PDF: start a child process.** `extract_pdf` (`pdf.py:170`) calls `_isolated` (`pdf.py:251`), which calls `isolate.run` (`isolate.py:135`).
   - The child is started with the "spawn" start method.
   - At most `MAX_PDF_READERS = 2` children run at once (`pdf.py:159`). A further read waits for a free slot.
   - As soon as the child starts, it sends the step `"opening"`.
   - The child runs `_read_file` (`pdf.py:292`). It copies the parent's limits into itself, reads the bytes and calls `read_pdf`.
   - If no child can be started (`isolate.NotStarted`), the read fails with "sci2audio could not start its PDF reader".

3. **PDF: open the file, check it, then read every page.** `read_pdf` (`pdf.py:331`):
   - It refuses an empty file. It then opens the document while holding the global `_PDFIUM` lock.
   - If PDFium cannot open the file, `_load_message` (`pdf.py:585`) chooses the message: password-protected, protected by DRM or a certificate (D-397), cut short (D-395), or "not a PDF, or the file is damaged".
   - `_check` (`pdf.py:363`) refuses a file that is cut short (D-395), whose owner forbids reading its text out (D-396), that has no pages, or that has more than `MAX_PAGES` pages (D-394).
   - `_pages` (`pdf.py:714`) loops over the pages and calls `isolate.report(f"page {n} of {total}")`. The parent passes that on as progress. A page PDFium cannot load fails the whole file, and the message names the page (D-398).
   - For each page, PDFium's character count is checked against `MAX_PAGE_CHARS` and `MAX_CHARS`. Then `_graphics` (`pdf.py:1560`) collects pictures and visible drawings, including those inside form XObjects, and `_lines` (`pdf.py:1022`) builds lines from the characters.

4. **PDF: from characters to lines** (inside `_lines`):
   - `_chars` (`pdf.py:1158`) yields a `_Char` for each character: its text, its style (font, size, bold, italic), its box, its angle, its extent along and across the line, its baseline, and whether it is unmapped or recovered. Between characters it yields a marker: a space the file holds, or one PDFium generated.
   - `_Line.accepts` (`pdf.py:922`) decides whether the next character continues the current line. It does not if:
     - the angle changes;
     - the character jumps back by more than half an em;
     - there is a gap of more than `LINE_GAP` em;
     - the vertical overlap is below the `SAME_LINE` share of the height.
   - `_Line._white` (`pdf.py:940`) decides whether to keep a space that PDFium generated. The rules for fractions and for sub- and superscripts live here (`SPACE`, `SHIFT`, and `_across_bar` with `FRACTION_BAR`).
   - `_accents_onto_letters` (`pdf.py:1089`) puts a line that holds only accents back onto the letters under them.
   - Each remaining line becomes a `TextLine` through `_text_line` (`pdf.py:1528`), which groups characters of the same style into `TextRun`s. Its id is `p{n}-l{i}`.
   - Only then does `_run_in` (`pdf.py:1061`) cut a "1) Hardware:" run-in heading off its paragraph. The rest of the line gets the id with "b" added.

5. **PDF: recognise letters if needed.** `_Sourceless` (`pdf.py:1286`) may have noted a font with no Unicode source. If so, `_with_letters` (`pdf.py:761`) reports the step `"letters"` and asks `_Sourceless.recognised()`, which calls `letters.recognise` for each such font, for that font's glyph-to-letter map.
   - It re-reads the pages that use those fonts with the letters (`_read_again`, step `"letters on page N of M"`).
   - It refuses any font with a page that `legibility.measure` still finds unreadable.
   - This happens in at most `LETTER_ROUNDS = 2` extra reads. A refused font's pages keep their first read.

6. **PDF: metadata, outline, and refusing a file with no text.** After the step `"outline"`:
   - `_metadata` (`pdf.py:602`) collects the title, the author (kept whole), the date (from `CreationDate`) and the language (`/Lang`, through `stated_language`).
   - `_outline` (`pdf.py:618`) turns the bookmarks into `OutlineEntry`s, up to `OUTLINE_DEPTH = 15` levels.
   - If no page has any line, the file is refused as a scan (`pdf.py:355-359`, D-393).

7. **PDF: page labels in a second child.** Back in the parent, `_with_stated_labels` (`pdf.py:192`) starts another child. It runs `_labels_of_file`, which calls `read_pdf_labels` (`pdf.py:628`) and reports the step `"page labels"`. The content is kept without labels if that child:
   - crashes, runs out of time or memory, or raises;
   - finds that the file's SHA-256 no longer matches the content's;
   - returns no label at all.

   The child also gives no labels after `LABEL_SECONDS = 10` (`pdf.py:143`).

8. **PDF: errors from the child.** `_stopped` (`pdf.py:303`) turns an `isolate.Stopped` into a user message:
   - the child did not start within 30 s, or ended while starting: "could not start its PDF reader";
   - memory: "too large or damaged (reading it needs more than 1 GB of memory)";
   - time: "too large or damaged (reading page 7 took more than 60 seconds)";
   - any other end: "the PDF is damaged (the PDF reader stopped unexpectedly)".

   A cancelled read becomes `ReadCancelled`.

9. **Plain text.** `read_text` (`text.py:341`):
   - `decode_text` (`text.py:250`) checks for an empty file, a file larger than `MAX_TEXT`, a PDF or a known binary signature. It then decodes using the byte-order mark, else UTF-8, else WHATWG Windows-1252 marked as guessed. Text that holds a NUL character is refused as "not a text file".
   - The line limit (`MAX_LINES`) and the paragraph limit (`MAX_PARAGRAPH`) are checked.
   - The text is split into paragraphs at blank lines, and white space is folded (`markup.fold`).
   - `document_tags` (`text.py:366`) tags each line `p`, `p, br`, `ul, li` or `ol, li`, with `br` added to the wrapped lines of a list item.
   - A file with no lines is refused ("the file holds no text"). The result is one `Page` whose `order` lists every line id.

10. **Markdown.** `read_markdown` (`markdown.py:86`):
    - decodes with the same `decode_text`;
    - checks the limits on lines, markup marks and block size;
    - renders HTML with markdown-it-py (`_parser`, `markdown.py:150`): CommonMark with tables, strikethrough, footnotes, dollar maths and front matter, using the roles an EPUB uses for notes and maths;
    - reads that HTML into one page with `markup.PageReader`.

    `_metadata` (`markdown.py:259`) fills `Metadata` from the front matter. It uses a small line reader of its own, not a YAML library. The outline stays empty, because headings are lines (D-343).

11. **EPUB.** `read_epub` (`epub.py:95`) works through these steps:
    - `_open` (`epub.py:169`) refuses an empty file, opens the zip and checks for DRM (`_Book.check_protection`, `epub.py:241`). Obfuscated fonts alone are fine (D-315).
    - `_Book.package` (`epub.py:256`) reads `META-INF/container.xml` and then the OPF package file.
    - `_Book.pages` (`epub.py:270`) makes one `Page` per spine document. One `Budget` covers the whole book. `PageReader` reads XHTML, HTML and SVG documents. An image in the spine becomes a page that holds only that picture.
    - `resolve_links` (`markup.py:498`) turns link placeholders into `link:<item id>` or `href:<as stored>`.
    - `_Book.outline` (`epub.py:311`) reads the navigation document, else the NCX. A damaged outline gives what could be read (D-311).
    - `_metadata` (`epub.py:495`) reads the Dublin Core fields (D-312).

12. **Shared HTML reading.** `PageReader` (`markup.py:219`) subclasses `TagLimitedParser`, which subclasses `HTMLParser` from `htmlparser.py`, a copy of CPython 3.13.18's HTML parser (#175).
    - Each block element (`_BLOCKS`, `markup.py:42`) becomes one `TextLine`.
    - Each run carries the tags of the elements around it.
    - Bold and italic follow the HTML default rendering (D-308).

13. **After extraction (the app's work).**
    - `unreadable(content)` (`app/readability.py:43`) uses `extraction.legibility` to decide, for PDFs only, whether to stop or warn.
    - `extract_pdf_cover` and `extract_epub_cover` supply the cover for output (`COVERS`, `job.py:69`).
    - `web/figures.py:43` imports `extract_pdf_regions` and `extract_epub_picture` for the player.
    - `app/pictures.py` and `app/audio.py` import helpers from `extraction.cover` and `extraction.epub.MAX_COVER`.

## Key concepts

- **"Extraction decides nothing" (D-63).** Extraction only records. It keeps items in the order the file stores them, which is only a hint. Headings, reading order and leaving things out are layout's job. Even unreadable text is only measured, and the app decides whether to stop (`legibility.py:5-7`). Where it lives: `extraction/__init__.py:3-4`, `core/content.py:3-5`.
- **Content / Page / TextLine / TextRun.** This is the hand-over format, defined in `core/content.py`.
  - A PDF page is a printed page.
  - An EPUB page is one spine document.
  - A text or Markdown file is one page.
  - A line is a sequence of runs, and each run has a single style.
- **Tags.** `TextRun.tags` are hints taken from markup. One example from a Markdown note mark is `("p", "sup", "a", "#fnref1", "role:doc-noteref", "link:<id of the note>")` (`tests/unit/test_extraction_markdown.py:233`). Plain text gets HTML-like tags (`p`, `br`, `ul`/`ol`, `li`) inferred from the shape of its lines, so layout handles every format the same way (`text.py:1-22`, `core/content.py:89-97`).
- **The child process (isolate).** PDFium is native code. It decodes before our limits can count anything, and a crash inside it would end the whole program. So each PDF read happens in a fresh process:
  - A thread inside the child checks memory every 20 ms.
  - The parent enforces a 60 s limit on each step, and allows 30 s for the child to start.
  - A crash ends only the child.

  Where it lives: `isolate.py:1-33`.
- **Steps and progress.** The child reports these steps: "opening" (sent by `isolate` itself), "page N of M", "letters", "letters on page N of M", "outline", "page labels" and, for player images, "region N of M". Each report restarts the step timer. The parent hands "page N of M" on as page progress (#343). Setting the cancel event kills the child at once (#344). Where it lives: `isolate.py:129`, `pdf.py:237-248`.
- **Glyph numbers / unmapped / recovered.** These apply to an embedded TrueType or OpenType font with no ToUnicode map, no encoding or glyph name PDFium knows, and no `cmap` or `post` table. Such a font gives glyph numbers as characters.
  - `Page.unmapped` counts those characters.
  - `Page.recovered` counts the ones whose letters were recognised from their shapes.

  Where it lives: `pdf.py:1286-1306`, `core/content.py:164-175`.
- **Legibility.** Each page gets three measures (`legibility.py:30-51`, `PageLegibility.unreadable` at `legibility.py:69`). A page is unreadable when any of them is past its limit:
  - the share of glyph numbers still not recovered: more than 50 %;
  - rare letter pairs: at least 5 % of at least 100 pairs, from a list of 72 pairs such as "qe" or "vn";
  - foreign letters: at least 20 % of at least 50.
- **Stated language.** Extraction only normalises the language the file states: the PDF's `/Lang`, the EPUB's `dc:language`, or the Markdown `lang` or `language` key. It does not detect a language. Detection (`guess_language`) is in `layout/language.py:47` (D-496). Where it lives: `language.py:22`.
- **Limits against hostile files.** Every reader has hard caps, for example on pages, characters, drawings and pictures, unpacked zip bytes, spine length, HTML items, tags, line or paragraph length and nesting depth. Past a cap the file is refused with a message naming the limit. Most say "too large or damaged". A text file over its byte or line limit gets "the file is too large; sci2audio reads …" (D-394, D-579, D-777).
- **Errors a user can see.** All of them start with the file name. Examples:
  - "the file is empty"
  - "not a PDF, or the file is damaged"
  - "the PDF is password-protected; remove the password and try again"
  - "the PDF is protected by DRM or a certificate; …"
  - "the PDF's owner does not allow its text to be read out; …"
  - "the PDF is cut short (an unfinished download?); download it again"
  - "the PDF holds no text; a scanned PDF needs text recognition, which sci2audio can't do yet"
  - "the PDF is too large or damaged (…)"
  - "not an EPUB, or the file is damaged"
  - "the EPUB is protected by DRM; …"
  - "the EPUB has no chapters"
  - "this is a PDF, not a text file; open it with the .pdf ending"
  - "the file holds no text"
  - "the Markdown is nested too deeply to read"
- **Cover and Region.** Both are kept outside `Content` (D-313).
  - `Cover` holds only JPEG or PNG bytes.
  - `PictureFile` also allows GIF and WebP, never SVG (`cover.py:9-12`). An EPUB cover in GIF or WebP comes back as a `PictureFile` of its first frame, and the app converts it to PNG (#134).
  - A PDF cover is the first page rendered to a 1,400-pixel PNG in a child process.
  - A missing cover never stops a job.

## Module map

The 14 `.py` files in `src/sci2audio/extraction/` total 7,116 lines. There is also one data file.

| Path | Lines | Role |
|---|---|---|
| `__init__.py` | 51 | Public API: 20 exported names (`__all__`) |
| `errors.py` | 12 | `ExtractionError` (file can't be read) and `ReadCancelled` (#344) |
| `language.py` | 31 | `stated_language`: normalises a stated language to a BCP 47 tag or "" |
| `legibility.py` | 109 | `legibility(content)`, `measure(page)`, `PageLegibility`, `RARE_PAIRS` |
| `cover.py` | 337 | `Cover`, `PictureFile`, size checks from the image header, `first_frame`, a tiny PNG writer |
| `markdown.py` | 342 | Markdown to HTML (markdown-it-py) to `PageReader`; front matter to `Metadata` |
| `glyphs.py` | 424 | Its own bounded TrueType reader, and `draw` (a glyph onto a 24×30 grid) |
| `letters.py` | 441 | `recognise`: matches drawn glyphs against reference fonts (Tinos, Arimo, Cousine, Caladea, Carlito) |
| `markup.py` | 520 | `PageReader` (HTML to lines and pictures), `Budget`, `Anchors`, `resolve_links`, `fold` |
| `epub.py` | 688 | Zip, container, OPF, spine, nav or NCX outline, DRM check, cover and picture lookup |
| `isolate.py` | 704 | Runs one function in a child process with memory, time and cancel control |
| `text.py` | 765 | Plain-text reading, the shared `decode_text`, inference of lists, titles and headings |
| `htmlparser.py` | 1,049 | Copy of CPython 3.13.18 `html.parser` and `_markupbase` (PSF licence header) |
| `pdf.py` | 1,643 | PDFium reading: checks, lines, graphics, outline, labels, cover, regions, letters |
| `data/letter-shapes.json.gz` | 244,189 bytes | Reference drawings: 20 styles × 216 letters on grid `[24, 30, -0.05, 1.05, 1.05, -0.3]`, with advances |

## Data shapes

- **`Content`** (`core/content.py:248`) has the fields `source: Source`, `pages: tuple[Page, ...]`, `metadata: Metadata` and `outline: tuple[OutlineEntry, ...]`. It checks that:
  - pages are numbered 1, 2, 3 and so on;
  - item ids are unique and not empty;
  - the outline starts at level 1 and each entry is at most one level deeper than the one before it.
- **`Source`** (`:29`) has:
  - `name`: a bare file name, never a path;
  - `format`: a `SourceFormat` (`"pdf"`, `"epub"`, `"markdown"` or `"text"`);
  - `sha256`;
  - `encoding`: set only for text and Markdown, for example `"utf-8"`, `"utf-16le"` or `"windows-1252"`;
  - `encoding_guessed`.
- **`Metadata`** (`:58`) has `title`, `authors: tuple[str, ...]`, `date` (for example `"2024"` or `"2024-03-01"`), `identifier` and `language`.
- **`Page`** (`:156`) has:
  - `number`, `lines`, `pictures` and `drawings`;
  - `width` and `height`, in points, or `None` for EPUB, text and Markdown;
  - `order`: the item ids in stored order, empty for PDF;
  - `unmapped`, `recovered` and `stated_label`.
- **`TextLine`** (`:117`) has `id`, `runs` and `box`. An id looks like `"p3-l12"`, or `"p3-l12b"` for the rest of a line after a run-in heading.
- **`TextRun`** (`:86`) has `text`, `font`, `size`, `bold`, `italic`, `box` and `tags`.
- **`Picture`** (`:135`) has `id` (for example `"p2-i1"`), `box`, `alt` and `ref` (where the file stores the image, such as its path inside the EPUB).
- **`Drawing`** (`:148`) has `id` (for example `"p2-d4"`) and `box`.
- **`Box`** (`:69`) has `x0`, `y0`, `x1`, `y1`. For a PDF these are points from the top left of the page as shown: its crop box, turned by its `/Rotate` (`pdf.py:6-7`).
- **`OutlineEntry`** (`:227`) has `title`, `level`, `page` and `item`.
- **Types of extraction's own:**
  - `PageLegibility(number, characters, unmapped, pairs, rare, letters, foreign, recovered)` (`legibility.py:56`)
  - `Cover(data, media_type)` and `PictureFile(data, media_type)` (`cover.py:47,64`)
  - `Region(page, box, scale=3.0)` (`pdf.py:482`)
  - `isolate.Stopped(reason, step)`, where `reason` is `"memory"`, `"time"`, `"ended"` or `"cancelled"` (`isolate.py:77`)
  - `text.Decoded(text, encoding, guessed)` (`text.py:242`)
- **Messages from the child to the parent** (sent at `isolate.py:377-400`, handled at `isolate.py:309-325`) are tuples: `("step", "page 3 of 400")`, `("log", LogRecord)`, `("done", result)` and `("raised", exception)`. The exit codes are `MEMORY_EXIT = 86` and `TIME_EXIT = 87`.

## Concrete examples

1. **Plain-text paragraphs** (`tests/unit/test_extraction_text.py:42-53`). The input `b"Title\n\nFirst line\nsecond line\n\n\nNext paragraph\n"` gives:
   - `("Title", ("p",))`
   - `("First line", ("p",))`
   - `("second line", ("p", "br"))`
   - `("Next paragraph", ("p",))`

   The ids are `["p1-l1", "p1-l2", "p1-l3", "p1-l4"]`, `order` holds the same ids, and `width` and `height` are `None`.
2. **Lists and dates** (`test_extraction_text.py:493-503`).
   - `"1. Introduction\n"` gives `[("p",)]`: a lone numbered line is not a list.
   - `"3. Oktober 1990 war ein Feiertag, ..."` stays `[("p",), ("p", "br")]`.
   - `"1. First point of a list\n2. Second point of a list\n4. not the third one\n"` gives `[("ol","li"), ("ol","li"), ("ol","li","br")]`.
3. **Glyph-number text** (`test_extraction_legibility.py:66-77`). German `"Das Buch wurde ..."` reads as text starting `"'DV %XFK ZXUGH"`, and English `"The book was ..."` as `"7KH ERRN ZDV"`. Every character counts as unmapped (`page.unmapped == page.characters`). The same text with its Unicode map gives `(unmapped, rare, foreign) == (0, 0, 0)` and is not unreadable (`:244-247`).
4. **Run-in heading split** (`test_extraction_pdf.py:97-101`). A bold or italic `"1) Hardware:"` followed by regular `"The board runs at 3 V."` becomes two lines, with the texts `("1) Hardware:", "The board runs at 3 V.")`.
5. **Accent stored apart** (`test_extraction_pdf.py:953-961`). `"Ana Marasovic, Swabha"` with its acute stored separately gives `["Ana Marasović, Swabha"]`.
6. **A fraction bar keeps a space** (`test_extraction_pdf.py:292-302`). `("1", "h", 0.2, 0.4, "so B = 1 h then more", 7)` keeps the space. With no bar, `("1", "h", 0.2, None, "so B = 1h then more", 7)` has none (#202, D-575).
7. **Language normalisation** (`test_extraction_language.py:28-56`):
   - `"en_US"` becomes `"en-US"`
   - `"und"` becomes `""`
   - `"ger"` becomes `"de"`
   - `"GER-DE"` becomes `"de-DE"`
   - `"fra"` stays `"fra"`
   - `"German"` becomes `""`
8. **Markdown front matter** (`test_extraction_markdown.py:341-356`). The front matter has `title: 'A Title: With Colon'`, two authors, `date: 2024-03-01T10:00:00Z`, `lang: de-CH`, `doi: 10.1/x` and `isbn: 978`. It gives `Metadata(title="A Title: With Colon", authors=("A. One","B. Two"), date="2024-03-01", identifier="10.1/x", language="de-CH")`. The only text line left is `"Heading"`.
9. **Messages for broken text files** (`test_extraction_text.py:160-180`). Each message starts with `"notes.txt: "`.
   - `b""` gives `"the file is empty"`.
   - White space only gives `"the file holds no text"`.
   - `b"%PDF-1.7..."` gives `"this is a PDF, not a text file; open it with the .pdf"`, which the code ends with `" ending"`.
   - A PNG, JPEG, GIF, gzip or zip header gives `"not a text file"`.

## Numbers

- **Source size:** 14 Python files with 7,116 lines in total (`grep -c "" src/sci2audio/extraction/*.py`). The largest is `pdf.py` at 1,643 lines. The copied `htmlparser.py` (1,049 lines) is excluded from ruff and from mutation testing (`pyproject.toml:155,179`).
- **Public API:** 20 names in `__all__` (`__init__.py:30-51`).
- **Lines that contain `ExtractionError(`:** 49 in total: epub 19, pdf 14, text 9, markdown 6, plus the class definition in `errors.py` (`grep -c`).
- **Tests:** 18 `tests/unit/test_extraction_*.py` files, with 11,298 lines and 627 top-level `def test_` functions. That counts functions, not parametrised cases. The largest are `test_extraction_text.py` (142) and `test_extraction_epub.py` (91).
- **Corpus:**
  - 8 PDF papers in `tests/corpus/papers/`;
  - 1 EPUB (`epub/wells-the-time-machine.epub`);
  - 2 Markdown samples and 2 text samples.
- **Reference letters:** 20 styles (5 families × 4 styles), with 216 letters each (read from the gz file).
- **Rare letter pairs:** 72 (counted in `legibility.py:46-50`).
- **History:** 53 commits touch `src/sci2audio/extraction`, from 2026-11-10 to 2026-12-01.
- **Key limits:**

| Limit | Value | Where |
|---|---|---|
| `MAX_PAGES` | 10,000 | `pdf.py:147` |
| `MAX_PAGE_CHARS` | 100,000 | `pdf.py:148` |
| `MAX_CHARS` | 10,000,000 | `pdf.py:149` |
| `MAX_PAGE_GRAPHICS` / `MAX_GRAPHICS` | 10,000 / 50,000 | `pdf.py:154-155` |
| `MAX_MEMORY` | 1 GiB | `pdf.py:157` |
| `STEP_SECONDS` | 60 | `pdf.py:158` |
| `LABEL_SECONDS` | 10 | `pdf.py:143` |
| `START_SECONDS` | 30 | `isolate.py:60` |
| `MAX_TEXT` | 64 MB | `text.py:46` |
| `MAX_LINES` (text / Markdown) | 500,000 / 250,000 | `text.py:50`, `markdown.py:66` |
| `MAX_PARAGRAPH` (text) / `MAX_BLOCK` (Markdown) / `MAX_LINE` (markup) | 4,000,000 characters each | `text.py:55`, `markdown.py:70`, `markup.py:35` |
| EPUB `MAX_MEMBER` / `MAX_TOTAL` | 64 MB / 512 MB | `epub.py:65-66` |
| EPUB `MAX_SPINE` | 10,000 | `epub.py:67` |
| `MAX_ITEMS` | 1,000,000 | `markup.py:27` |
| `MAX_MARKUP` | 2,000,000 | `markup.py:32` |

- **Timing:** on macOS arm64 (GitHub runner), the 28-page arsiwalla paper reads in 1.26 s through the child, against 1.07 s in-process. The child's peak memory is 61 MB (`docs/baseline.md:127-147`, nightly run of 2026-12-01).

## Design decisions and their reasons

- **D-63, extraction decides nothing.** Every judgement lives in layout or in the app. Unreadable pages are measured but not acted on (`legibility.py:5-7`). Import-linter's layers contract, which names D-46 and D-63, keeps extraction importing only `core` (`pyproject.toml:232-240`).
- **D-65, one global lock.** "PDFium crashes when two threads call it at once, even for different files." So every call goes through `_PDFIUM`, which the module docstring calls the one piece of global state the stage has (`pdf.py:9-11`). The reader-slot counter `_READERS` (`pdf.py:160`) is also module level.
- **D-581, #185, #28: the child process.** PDFium decodes streams and loads pages before our limits can count anything. So memory and time have to be limited from outside. There is no reading without a child: if no child can start, the read fails (`pdf.py:269`).
- **D-628, Ctrl-C.** SIGINT is held back while the child starts, and the child ignores it, so only the parent's cancel ends the child (`isolate.py:256-277`, `:368`).
- **#1442, traps.** Only in the labels child, `leave_on_trap` makes a PDFium trap end the child quietly, so macOS does not show "Python quit unexpectedly" (`isolate.py:403-427`).
- **#41, page labels in a second child.** PDFium aborts on some page-label tables, and "a crash or time-out there costs only the labels, never the file" (`pdf.py:22-24`).
- **D-393 to D-398, PDF refusals:**
  - no text means a scan (D-393);
  - size limits against hostile files (D-394);
  - a cut-short file is found through `%%EOF` and a search for object starts (D-395, #188);
  - the owner forbids reading the text out (D-396);
  - DRM or a certificate (D-397);
  - a page that can't be loaded fails the whole file, and the message names the page (D-398).
- **D-762, a narrowed font rule.** Only embedded TrueType or OpenType fonts without `cmap` or `post` count as unmapped. TeX's math fonts and matplotlib's Type 3 fonts are left out, because in the corpus they set symbols and correct text (4 of 8 papers, 22 to 96 characters each, docs/unreadable-pdf-text.md:36-40).
- **D-789, #618, letter recognition.** Glyphs are matched against open fonts with the same widths as the Office fonts, with no OCR. The thresholds were measured (docs/unreadable-pdf-text.md:143-171) and are recorded in `docs/decisions.md:21`. A monospaced font is always refused.
- **D-772.** The app stops or warns only for PDFs (docs/unreadable-pdf-text.md:198-200, `app/readability.py:45`).
- **D-305, standard library for EPUB.** Container, package and NCX XML that declares an entity is refused (`_xml`, `epub.py:333`). **D-315:** an EPUB under DRM is refused, while obfuscated fonts alone are fine.
- **#175, D-777, the copied HTML parser.** Broken markup reads the same on every Python version (`htmlparser.py:1-3`).
- **D-340, D-341, Markdown through the EPUB page reader.** Markdown goes through HTML and the same page reader as EPUB, and notes and maths get EPUB roles, so layout sees one shape. D-342 covers front matter and D-343 the empty outline.
- **D-345 to D-347, encoding.** Byte-order mark first, then UTF-8, then WHATWG Windows-1252 marked as guessed; clear messages for empty, binary and oversized files.
- **D-313, covers apart from `Content`.** A missing cover never stops a job. D-579 adds pixel limits read from the image header, because ffmpeg decodes the whole frame.
- **#237, D-513 to D-515, stated language.** Every extractor uses the same `stated_language` rule.
- **D-267, D-268, D-311, outlines.** PDF bookmarks and EPUB outlines are capped at 15 levels. A damaged outline never fails the file.
- **Plain-text structure (#466, #570, #812, #827, #893 and others).** The rules that infer structure in plain text have grown through many issues (see the docstrings of `_title` and `_reference` in `text.py`).

## Diagram ideas

1. **Format dispatch and the hand-over.**
   - Nodes: `.pdf`, `.epub`, `.md/.markdown`, `.txt`, `extract_pdf`, `extract_epub`, `extract_markdown`, `extract_text`, `decode_text`, `markdown-it HTML`, `PageReader (markup.py)`, `Content`, `layout.build_document`.
   - Arrows:
     - `.txt` → `extract_text` → `decode_text` → `Content`
     - `.md` → `extract_markdown` → `decode_text` → `markdown-it HTML` → `PageReader` → `Content`
     - `.epub` → `extract_epub` → `PageReader` (one per spine document) → `Content`
     - `.pdf` → `extract_pdf` (child process) → `Content`
     - `Content` → `layout`
   - Side arrows:
     - `.pdf`/`.epub` → `Cover` → output
     - `Content` → `legibility` → `app.readability` (stop or warn, PDF only)
2. **The PDF child-process sequence.**
   - Lanes: Parent (`extract_pdf`, `isolate.run`, `_wait`) and Child (`_child`, the `_watch` thread, `read_pdf`).
   - Messages:
     - spawn
     - child → `("step","opening")`
     - child → `("step","page 1 of N")` …, and the parent calls `pages(n, N)` for progress
     - child → `("step","letters")` (only if needed), then `("step","outline")`
     - child → `("done", Content)`
     - the parent starts a second child (`_labels_of_file`, step "page labels") → `("done", labels)` → `replace(page, stated_label=…)`
   - Failure branches:
     - The watch sees memory over 1 GiB → exit 86 → `Stopped("memory")` → "too large or damaged".
     - A step runs over 60 s → the parent kills the child → `Stopped("time","page 7 of 400")` → "reading page 7 took more than 60 seconds".
     - The cancel event is set → kill → `ReadCancelled`.
3. **Characters to lines inside one PDF page.**
   - Nodes: PDFium character i → `_char_text` / `_Sourceless.key` → `_Char` → `_Line.accepts?`
   - The no-branch starts a new `_Line`. The yes-branch goes to `_Line.add`, which uses `_white` and `_across_bar` to decide on a space.
   - Then all lines → `_accents_onto_letters` → `_text_line` (runs by style, id `p{n}-l{i}`) → `_run_in` split (`…b`) → `TextLine`s.
4. **The pipeline for unreadable fonts.**
   - Nodes: a character PDFium can't map → `_sourceless` / `_names_no_glyph` (TrueType or OpenType with no cmap and no post?) → `Page.unmapped++` and `Usage` (glyph counts, widths, words) → after the last page, `letters.recognise`.
   - `recognise` runs:
     - identity check: the PDF widths match the program's advances for at least 95 % of at least 8 glyphs, with at least 3 different widths;
     - nearest style, one of 20;
     - nearest letter for each glyph, at a distance of at most 0.35;
     - close calls, settled through `COMMON_LETTERS` and then `COMMON_WORDS`;
     - accept the font if at least 95 % of occurrences are recognised and the mean distance is at most 0.2.
   - Then `_read_again` → `measure().unreadable?`
     - Yes: refuse the font and keep the first read (at most 2 rounds).
     - No: the letters are kept and counted in `Page.recovered`.
   - Finally `legibility` → `app.readability.unreadable`: stop if the unreadable pages hold more than half the characters, else warn.

## Surprising or easy-to-misunderstand things

- **There is no HTML input format.** HTML is read only inside EPUB documents and as HTML that Markdown renders or contains. `EXTRACTORS` has no `.html` entry (`job.py:60-66`), and `SourceFormat` has no HTML value (`core/content.py:19-25`).
- **Extraction does not detect language.** It only normalises what the file states. The guess from the text is in `layout/language.py:47` (`guess_language`, D-496).
- **`read_pdf` has no memory or time limit of its own.** Its counting limits (pages, characters, graphics) still apply. Only `extract_pdf`, `extract_pdf_cover`, `extract_pdf_regions` and the labels read run in a child. `read_pdf` "reads bytes in this process, without those limits: it is the child's own work" (`pdf.py:20`). Tests call `read_pdf` directly.
- **Page labels are never part of `read_pdf`.** They are added afterwards by a second child, and dropped without a word on any problem (`pdf.py:192-219`).
- **The limits are copied into the child.** They are sent as a dict and applied with `globals().update(limits)` (`pdf.py:262`, `277-289`, `294`). So a test that lowers a limit in the parent lowers it in the child too.
- **The memory limit works differently on each system.** Linux uses `RLIMIT_AS` at twice the limit and Windows uses a job object. macOS has only the 20 ms watch (`isolate.py:543-551`, docs/baseline.md:149-170).
- **A space PDFium inserts is not trusted.** A generated space is kept only where the white of a real space stands, because of TeX sub- and superscripts and fractions (`pdf.py:72-87`). A digit stacked directly under a digit does keep a space (#128). That is why "1/2" set as stacked digits reads "1 2", not "12".
- **Soft hyphens and line-end hyphens are kept as printed.** Joining hyphenated words is a text step (TP-02), not extraction (`pdf.py:134`; for plain text see `test_extraction_text.py:84`).
- **`unmapped` may exceed `characters` on pages built later.** `core.Page` checks only that `unmapped` is not negative and that `recovered` is between 0 and `unmapped`, because later stages build partial pages (#574, `core/content.py:168-171`, `:197-203`).
- **A monospaced font (Courier New) is never recognised.** When every glyph has the same width, the widths can't show that the codes are glyph numbers (docs/unreadable-pdf-text.md:82-85).
- **The PDF `Author` entry is kept whole.** It is never split, because "Last, First" makes any split a guess (`pdf.py:604-606`). EPUB and Markdown give separate authors.
- **An unclosed `<!--` in Markdown hides the rest of the file on purpose.** GitHub and browsers do the same (`markdown.py:24-28`). Footnotes that nothing cites are dropped too.
- **Markdown front matter is not parsed by a YAML library.** A small line reader takes `key: value`, lists and `>`/`|` blocks, and ignores anything else (`markdown.py:259-262`).
- **The plain-text "structure" is a large set of heuristics.** It covers lists, titles, dates and ordinals, reference-entry shapes (APA, Chicago, Vancouver) and Roman-numeral part headings. These rules take more than half of `text.py`'s 765 lines. It is the most rule-dense code in the stage, even though "plain text" sounds trivial.
- **SVG is never served as a picture**, because "served from the app's own address, its script would run there" (`cover.py:10-11`). An SVG document in an EPUB's spine is still read as markup for its text (`_XHTML_TYPES`, `epub.py:81`).

## Corrections made

- **Step 1:** added that `check_readable` raises `UnsupportedFileError`, and that `read_document` also turns `OSError` into `UnreadableFileError`.
- **Step 2:** added that the child itself sends "opening", and the `NotStarted` failure.
- **Step 3:** added `read_pdf`'s empty-file check, `_load_message` (password, DRM or certificate D-397, cut short), the per-page character limits, and D-398 for a page that can't be loaded.
- **Step 4:** the order was wrong. `_text_line` builds the `TextLine` first and `_run_in` cuts it afterwards; the brief listed `_run_in` before `_text_line`. Also made "jumps back" precise (more than half an em) and noted that `_chars` yields space markers between characters.
- **Step 5:** `letters.recognise` is called through `_Sourceless.recognised()`. Added the "letters on page N of M" step and that a refused font's pages keep their first read.
- **Steps 6-7:** added `OUTLINE_DEPTH`, the "page labels" step, `LABEL_SECONDS`, and the other cases where labels are dropped (the child raises, or no label at all).
- **Step 8:** added the "starting" case and the exact message texts.
- **Step 9:** added the NUL check, `MAX_PARAGRAPH`, the "holds no text" refusal, and `order` on the text page.
- **Step 10:** listed the markdown-it dialect; front matter is read by a small line reader, not a YAML library; added D-343 (outline empty).
- **Step 11:** `check_protection`, `package`, `pages` and `outline` are `_Book` methods. Added D-315, one `Budget` per book, SVG spine documents, and D-311/D-312.
- **Step 12:** `PageReader` subclasses `TagLimitedParser`, which subclasses the copied `HTMLParser`, so not directly. Added D-308.
- **Step 13:** `COVERS` is at `job.py:69`, not 68. Added the other consumers, `app/pictures.py` and `app/audio.py`.
- **Steps and progress:** the brief's list of child steps was incomplete. Added "letters on page …", "page labels" and "region N of M".
- **Glyph numbers:** added the condition "no encoding or glyph name PDFium knows".
- **Limits:** not every refusal says "too large or damaged"; text files say "the file is too large; …". Added a new key concept, "Errors a user can see", with real messages (the scope asks for them).
- **Cover:** added the GIF/WebP first-frame `PictureFile` path (#134) and the PDF cover at 1,400 pixels.
- **Example 2:** the citation now covers the count-up test (`:500-503`).
- **Example 3:** the cited test asserts `unmapped == characters`, not `unreadable`. The `(0, 0, 0)` assertion is at `:244-247`, not inside 37-70.
- **Examples 4, 6, 8 and 9:** adjusted line ranges. Example 9 notes that the PDF message continues with " ending" and lists the other binary headers.
- **Data shapes:** `Region` is at `pdf.py:482`. Added the `utf-16le` encoding example, the `"2024"` date form and the outline nesting check. Gave where the pipe messages are sent as well as where they are handled.
- **Numbers:** clarified that the `ExtractionError(` count counts lines, including the class definition. Spelled out the corpus (2 Markdown and 2 text samples). Added `LABEL_SECONDS`, `MAX_PARAGRAPH`/`MAX_BLOCK`/`MAX_LINE`, `MAX_MEMBER` and `MAX_SPINE` to the table.
- **Timing:** named the paper (arsiwalla) and the machine (GitHub runner).
- **D-65:** "the stage's only global state" is the docstring's claim. Noted that `_READERS` is also module level.
- **#1442:** widened the line range to cover the whole `leave_on_trap` function (403-427).
- **D-762:** used the doc's exact wording: symbols and correct text, 4 of 8 papers, 22 to 96 characters.
- **D-772:** added `app/readability.py:45`.
- **Surprising things:**
  - `read_pdf` lacks the memory and time limits but keeps its counting limits; the brief said it has "no safety limits".
  - The labels read also runs in a child.
  - The digit-under-digit space is #128.
  - `core.Page` also checks `recovered`.
  - Added the front-matter reader and SVG spine documents.
  - Replaced "about 500 lines" with "more than half" (estimate about 550).
- **Diagram 2:** added the "page labels" step. **Diagram 4:** the identity rule is 95 % of at least 8 glyphs with 3 widths, and close calls use `COMMON_LETTERS` before `COMMON_WORDS`.
- **Tag example:** `link:p1-l5` was invented. It is now marked as the note's id, with its source (`test_extraction_markdown.py:233`).
- **Why it exists:** replaced the loose "zip/PDF bombs" phrasing with the source's own claim (`isolate.py:3-4`).
