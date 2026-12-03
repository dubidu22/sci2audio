## One-paragraph summary

The layout stage (`src/sci2audio/layout/`, 21 files, 7,337 lines) sits between extraction and text preparation. It takes a `Content` object: every page's text lines, pictures and vector drawings, each with its box, font and size, but with no decisions made. It returns a `Document`: a flat tuple of `Block`s in reading order, each with a kind (paragraph, heading, footnote, caption, list item, furniture, table, formula, figure, code), plus a section tree, page labels and the document's language. It decides only structure and never rewrites text. A block's text is its lines joined by `\n`, and every extracted item ends up in exactly one block (`core/document.py:236-239` refuses anything else). One function drives it all: `build_document` (`layout/build.py:51`). PDFs go through a geometric pipeline of about 15 steps. EPUB, Markdown and plain text, which have no positions, go through a separate tag-based reader (`tagged.py`).

## Why it exists (the problem it solves, in the user's terms)

A PDF has no reading order. It stores glyphs at coordinates. Read naively, a two-column paper jumps between columns mid-sentence, reads "Journal of Tests 2026" and the page number aloud on every page, puts footnotes in the middle of a sentence, and speaks Python code or equations letter by letter. Layout makes the audiobook follow the page the way a human reader would:

- columns are read left then right
- running heads and page numbers are marked as furniture, so a text step can drop them with a marked edit
- footnotes, figures, tables, formulas and code become their own blocks (the last four are "placeholders", for which a short notice is spoken, D-55, D-542)
- paragraphs are joined across column and page breaks
- headings become chapters

D-63 split this out of extraction on purpose. Extraction "records … without deciding anything", and layout decides (`core/content.py:1-9`).

## How it works, step by step

PDF path: `build_document` in `build.py:51-100`.

0. **Choose the path.** `tagged.positioned(content)` (`tagged.py:112`): if no item on any page has a box, `build_tagged` reads the document from its HTML/Markdown tags and the rest of this list is skipped.
1. **Whole-document measurements.** These happen in `_Layout.__init__` (`build.py:163`):
   - `furniture.edges` finds the top and bottom bands.
   - `furniture.find_furniture` labels every furniture line by id (page number, running head, footer, side stamp, line number, contents).
   - `furniture.head_labels` reads page numbers printed inside running heads.
   - `geometry.body_size` takes the most common run size, weighted by characters.
   - `geometry.text_area` takes the left and right text edges, ignoring 10% of lines on each side.
   - `code.body_text` decides whether the document is "typed" (mostly typewriter letters), in which case nothing counts as code.
2. **Read each page in order.** `_Layout.read` (`build.py:178`):
   - It drops furniture lines and detects a sidebar (`_sidebar`: at least 5 lines outside the text area, with a median size below body).
   - It groups touching graphics into figures with `order.figures` / `order.touching` (a union-find sweep, `figure_reach` 2 pt).
   - It calls `order.reading_order` (`order.py:171`). Elements wider than 55% of the text area cut the page into horizontal **bands**. In each band, `gutters` finds vertical white strips at least 0.8 em wide that at most 10% of items cross, with a real column (at least 5 items, at least 25% of the width) on each side. `across` turns a display formula spanning the gutter into one element. `_read_band` / `_read_column` read the columns left to right, recursing inside each column up to `column_depth` = 3 levels when the inner columns are "running text" (`_running`: justified or ragged-right prose). `by_rows` reads leftovers top to bottom, left to right.
   - It also counts the page's columns (`PageOrder.columns`, `nested`).
3. **Turn the page into units.** `_Layout.units` (`build.py:212`): top-band furniture first, then the body. `paragraphs.rows_of` joins the pieces of one printed line, including fraction denominators under a bar (#322). `paragraphs.split_cells` keeps table cells apart when their white lines up with the row above or below. `paragraphs.make_row` builds `rows.Row` objects. Graphics become `figure_text.Held` units. Then the rest of the furniture, then items without a position.
4. **Rules about rows.** `rows.row_rules` (`rows.py:56`) measures the document's line pitch (the median baseline step) and builds a `RowRules` that answers "does this row continue that paragraph?" (`continues`, `_breaks`: size change, bold change, short line, indent, outdent, more white than the pitch plus 0.4 em).
5. **Figure text.** `figure_text.figure_text` decides once which rows are a figure's labels, ticks or caption (roles `RUNNING`, `GUTTER`, `LABEL`, `COLUMN_TOP`), so that they never join prose (#1548).
6. **Paragraphs.** `paragraphs.Paragraphs.blocks` (`paragraphs.py:527`) is a state machine. A paragraph can be set **aside** when a footnote or float interrupts it and **resume** after it. Figures and furniture met while a paragraph is open **wait** until it closes.
7. **Footnotes.** `footnotes.find_footnotes`: a thin rule (at most 1.5 pt) in the lower half of the page, starting at a column's left edge, 2 em wide or more and at most half the column. Smaller text below it is split into notes at marks.
8. **Captions.** `captions.find_captions`: "Table 2:", "Figure 1.", "Algorithm 1" (bold label) and German forms become CAPTION blocks.
9. **Graphics / floats.** `graphics.find_graphics`: from each caption it walks outward to collect the table or figure, producing TABLE or FIGURE placeholders. Uncaptioned graphics:
   - repeated on 2 or more pages: furniture
   - thin rules or small marks: join a neighbouring block
   - anything else: a FIGURE
10. **Formulas.** `formulas.find_formulas`: an equation number "(N)" near the column's right edge, or an indented math-font chain (at least 40% math letters), becomes a FORMULA, cutting the paragraph around it.
11. **Lists.** `lists.find_lists`: at least two blocks in a row with markers in sequence become LIST_ITEMs.
12. **Page order repair.** `build._in_page_order` (D-434): a block that waited behind a paragraph running onto the next page moves back next to its own page.
13. **Headings and sections.** `headings.find_headings`: short, bold or larger blocks; numbered levels; Roman/IEEE numbering; PDF outline as a second signal; `section_tree`.
14. `graphics.link_captions` sets each caption's `describes` index.
15. `code.find_code` joins runs of all-monospace paragraphs into CODE blocks.
16. `language.choose_language`.
17. `inline_code.tag_inline_code` adds the run tag `"code"` to typewriter words inside prose, giving a new `Content`.

The `Document` is built at `build.py:92`. Its only caller in the app is `app/job.py:345`: `build_document(content, LayoutSettings(language=settings.language))`.

## Key concepts

- **Element** (`order.py:41`): one thing to order. It is one text line, one figure (a group of graphics) or one cross-column formula (its lines).
- **Band / gutter / column** (`order.py`): a band is a horizontal strip between wide items. A gutter is a vertical white strip inside a band. A column is what lies between gutters. The cutting recurses (#32, D-67).
- **Row** (`rows.py:39`): one printed line, made of pieces (extraction splits lines at wide gaps, #27), plus its column's `left`/`right`, page, size, bold flag and any fraction `bars`.
- **Held / Unit** (`figure_text.py:46-62`): a block that is never joined (figure, furniture, positionless line). It carries an `inline` flag for marks drawn inside a line (#163). `Unit = Row | Held`.
- **Furniture** (`furniture.py`, `core FurnitureRole`): text that belongs to the page rather than the reading. It still becomes a block, so nothing is lost. TP-01 removes it later with a marked edit.
- **Placeholder** (`core/document.py:39`): TABLE, FORMULA, FIGURE and CODE. A short notice is read instead of their text.
- **Label** (`Block.label`): the printed identifier ("2.1", "*", "Table 2", "16a", "(a)"). It must appear in the block's text (`document.py:113`).
- **Part** (`document.py:69`): `(item id, start offset)`. It links every character range back to an extracted line or graphic, for read-along.
- **Body size / em**: the most common character size. Every threshold in "em" is multiplied by it (`settings.py:12-14`).
- **Typed document** (`code.BodyText`, #794): if most letters are typewriter type, nothing is treated as code, so a typed memo is still read.
- **Contingent run** (`figure_text.Contingent`, GLOSSARY.md): a gutter figure's rows after a row that ends no sentence. Whether they are figure text is settled only when the paragraph builder reaches them.

## Module map

| path (`src/sci2audio/layout/`) | lines | role |
|---|---|---|
| `__init__.py` | 15 | exports `build_document`, `LayoutSettings`, `guess_language`, `COMMON_WORDS` |
| `build.py` | 321 | orchestrator: `build_document`, `columns_per_page`, `_Layout`, `_in_page_order` |
| `settings.py` | 188 | `LayoutSettings`: 80 frozen threshold fields, passed per job (no global state) |
| `geometry.py` | 281 | shared measuring: `union`, `holds`, `same_row`, `VerticalIndex`, `text_area`, `body_size`, `separators` (space or no space between pieces), fraction `Bars` |
| `order.py` | 705 | reading order: bands, gutters, nested columns, cross-gutter formulas, figure grouping |
| `furniture.py` | 627 | running heads, page numbers, footers, side stamps, line numbers, printed tables of contents, page labels |
| `rows.py` | 375 | `Row`, `RowRules`: paragraph-break rules, hyphen and sentence ends |
| `figure_text.py` | 439 | which rows are a figure's labels or caption (`Role`, `FigureText`, `Contingent`) |
| `paragraphs.py` | 753 | printed-line assembly, table-cell splitting, the `Paragraphs` state machine |
| `footnotes.py` | 239 | footnote rule zones, marks, note blocks |
| `captions.py` | 126 | caption labels (English and German), cutting algorithm and listing lines off a caption |
| `graphics.py` | 752 | floats walked from captions; uncaptioned graphics as figure, furniture or a joined mark; plots |
| `formulas.py` | 476 | display formulas from equation numbers or math-font chains |
| `maths.py` | 47 | equation-number regexes, `math_letters` share |
| `lists.py` | 190 | list markers in sequence, LIST_ITEM blocks |
| `headings.py` | 701 | heading detection, numbering (Arabic, Roman, letter, "1)"), outline, front matter, `section_tree` |
| `code.py` | 273 | monospace detection, `BodyText`, CODE blocks, listing captions |
| `inline_code.py` | 107 | tags typewriter runs in prose with `"code"` |
| `split.py` | 115 | cutting blocks at line starts, `read_rows` for placeholder text |
| `tagged.py` | 514 | the separate path for EPUB, Markdown and text (by tags) |
| `language.py` | 93 | function-word language guess, `choose_language` |

Core types used: `core/content.py` (306 lines, input) and `core/document.py` (283 lines, output).

## Data shapes

**Input**, `Content` (`core/content.py:248`):

- `Content`: `source: Source(name, format, sha256, encoding, encoding_guessed)`, `pages: tuple[Page]`, `metadata: Metadata(title, authors, date, identifier, language)`, `outline: tuple[OutlineEntry(title, level, page, item)]`.
- `Page`: `number`, `lines`, `pictures`, `drawings`, `width`, `height`, `order` (for tagged formats only), `unmapped`, `recovered`, `stated_label`.
- `TextLine`: `id`, `runs`, `box`.
- `TextRun`: `text`, `font`, `size`, `bold`, `italic`, `box`, `tags`.
- `Picture`: `id`, `box`, `alt`, `ref`.
- `Drawing`: `id`, `box`.
- `Box`: `x0`, `y0`, `x1`, `y1`, in points, measured from the top left.

**Output**, `Document` (`core/document.py:213`):

- `Document`: `content`, `language`, `blocks`, `sections`, `page_labels`, `language_source` (`setting|file|text|fallback`), `language_guess: LanguageGuess(language, words, german, english)`.
- `Block`: `kind`, `text`, `parts: tuple[Part(item, start)]`, `describes` (a caption's index of its placeholder), `role` (`FurnitureRole`: `page-number`, `running-head`, `footer`, `side-stamp`, `line-number`, `contents`, `sidebar`), `label`.
- `Section`: `title`, `level`, `start`, `end` (block range), `children`, `publisher`.

**Internal shapes:**

- `Element(box, line, graphics, lines)`
- `PageOrder(ordered, columns, sides, nested)`
- `Row(pieces, box, left, right, page, size, bold, bars)`
- `Held(block, page, inline, box, graphics)`
- `RowRules(settings, rows, pitch, body, typed, earlier, later)`
- `BodyText(typed, size)`
- `furniture.Edges(settings, first_row)`
- `graphics.Links(named)`

**Truth files** (`tests/corpus/truth/*.toml`, 14 files): keys include `pages`, `columns`, `nested_columns`, `headings [{level, text}]`, `furniture [{kind, pages, text}]`, `footnotes`, `tables`, `figures`, `algorithms`, `formula_numbers`, `code_blocks` (e.g. `joss2021-waskom-seaborn.toml`).

## Concrete examples

1. **Captions** (`tests/unit/test_layout_captions.py`): the input lines `"Table 2: Results on the test set."` and `"Figure 1. A plot of the data."` give CAPTION blocks `("Table 2", "Table 2: Results on the test set.")` and `("Figure 1", "Figure 1. A plot of the data.")`. But `"Listing 1 shows the loop."` gives no caption (running text).
2. **Numbered list in one block**: `"1. First Party Collection"`, `"2. Third Party Sharing"`, `"3. User Choice"` set as one paragraph are cut into LIST_ITEMs `("1.", "1. First Party Collection")`, `("2.", "2. Third Party Sharing")`, `("3.", "3. User Choice")`. `"1. Only this line is numbered."` alone gives `[]` (a list needs at least two items).
3. **Footnotes** (`test_layout_footnotes.py`): rows below a rule `"1" " The first note,"`, `"going on."`, `"2" " The second note."` give `("1", "1 The first note,\ngoing on.")` and `("2", "2 The second note.")`. A note cut at wide gaps (`"A note set"`, `"with wide gaps"`, `"in it."`) gives `("3", "3 A note set with wide gaps in it.")`.
4. **Formulas** (`test_layout_formulas.py`): a math line `"x = y + z"` plus a separate line `"(1)"` at the right edge gives the FORMULA `("1", "x = y + z (1)")`, and the paragraphs before and after it stay separate. `"(16a)"` gives the label `"16a"`.
5. **Running heads** (`test_layout.py:656`): `"Journal of Tests 2026"` at y 30 and page numbers at y 770 on 3 pages give the furniture roles `["running-head", "page-number"] * 3` and `page_labels == ("1", "2", "3")`. The same text quoted mid-page on page 2 stays a PARAGRAPH.
6. **Language** (`test_layout_language.py:90`): `"Der Hund und die Katze. The dog and the cat. 42 x2"` gives `(words, german, english) == (11, 3, 3)` and the language `""` (too few common words, and the two languages tie).
7. **Inline code** (`test_layout_inline_code.py:39`): runs `"Write the rule"` (Times), `" x => x + 1"` (Courier), `" as shown."` give one PARAGRAPH `"Write the rule x => x + 1 as shown."`, with only `" x => x + 1"` tagged `code`.
8. **Tagged path** (`test_layout_tagged.py:104`): `"Roses are red,"` (p), `"violets blue;"` (p, br), an image, then `"sugar is sweet"` (p, br) give `("paragraph", "Roses are red,\nviolets blue;")`, `("figure", "")`, `("paragraph", "sugar is sweet")`.
9. **Page labels** (`furniture.page_label` docstring): "39" from `"- 39 -"` or `"Page 39 of 40"`.

## Numbers

- **Source:** 21 `.py` files, 7,337 lines (`wc -l src/sci2audio/layout/*.py`). The largest are `order.py` 705, `paragraphs.py` 753, `graphics.py` 752 and `headings.py` 701.
- **Functions and methods:** 370 (`grep -c "^def \|^    def "` summed).
- **Thresholds:** 80 fields in `LayoutSettings` (counted by parsing `settings.py` with `ast`, `AnnAssign`). That includes 14 math font prefixes, 10 front-matter names and 8 English section names.
- **Cited reasons:** 91 distinct issue numbers (`#NN`) and 61 distinct D-numbers in the layout source (`grep -ohE`, unique).
- **Tests:** 21 `tests/unit/test_layout*.py` files with 13,386 lines and 671 test functions (`grep -c "^def test_"` and similar, summed; parametrized cases count once). The biggest are `test_layout.py` (118 tests) and `test_layout_headings.py` (99).
- **Corpus:** 8 papers in `tests/corpus/papers`, 14 truth files in `tests/corpus/truth`.
- **History:** 69 commits touch `src/sci2audio/layout`, the first dated 2026-11-12 (`git log`).

## Design decisions and their reasons

- **D-63:** layout is its own stage. Extraction decides nothing. Pipeline: `extraction → layout → textprep → voices → output`.
- **D-46 / import-linter** (`pyproject.toml:231-240`): layout sits in the same layer as the other stages and may import only `sci2audio.core`.
- **D-67:** three-PR plan for layout. Columns from white gutters, cut recursively; paragraphs joined across breaks.
- **D-55, D-542:** formulas and code are placeholders, not read aloud. Colin's v1.0.0 listening test said "python code is read … should … be referenced".
- **D-88 to D-92:** floats walked from captions (D-88 to D-91, revised by D-92).
  - D-89: nowak's Figure 1 holds two algorithms and is one block named by three captions.
  - D-90: a lone rule joins the previous block.
  - D-91: a graphic repeated on every page is running-head furniture.
  - D-92: an uncaptioned figure takes no text.
- **D-93:** a formula stands in place and cuts its paragraph.
- **D-322 to D-327:** a body-size running head needs the same text on most pages. Running heads in a small type area: D-502 to D-504 (one shared `Edges.band` function).
- **D-405:** documents without positions are read from their tags. **D-434:** blocks stay in page order after a paragraph is cut.
- **D-494 to D-496:** language order is setting, then file, then text guess (3:1 with at least 20 words). The file loses if the text is clearly the other of English/German.
- **D-506 / #235:** caption names in English and German for every document.
- **#794:** one `body_text` judgement shared by paragraphs, captions and `find_code`.
- **#1548:** figure text is decided before joining rows.
- **#1552:** figure labels are passed to graphics.

## Diagram ideas

1. **Pipeline.** `Content` → [positioned?] → no: `build_tagged` → `Document`. Yes: `_Layout(edges, find_furniture, body_size, text_area, body_text)` → per page `read` (`reading_order`) → `units` (`Row`/`Held`) → `row_rules` → `figure_text` → `Paragraphs.blocks` → `find_footnotes` → `find_captions` → `find_graphics` → `find_formulas` → `find_lists` → `_in_page_order` → `find_headings` → `link_captions` → `find_code` → `choose_language` → `tag_inline_code` → `Document`.
2. **Page geometry.** A page rectangle. The top band (10% of the height) holds the running head, the bottom band the page number. A wide title cuts band A. Two columns are separated by a gutter (at least 0.8 em of white). A wide figure is cut at its middle into band B. A footnote rule sits at the bottom left with notes below it. Number the reading order 1 to N on the elements, and show an inner two-column block recursing.
3. **Content to Document mapping.** On the left, `TextLine` ids p1-l1 … with boxes and runs. On the right, Blocks, each listing `Part(item, start)` arrows back to the line ids. Furniture lines point into a FURNITURE block, and a figure's drawings into a FIGURE block. Note "every item in exactly one block".
4. **Paragraph state machine.** States `open`, `aside` (with `held`) and `waiting`.
   - From open, a row that `continues` stays in open.
   - From open, `_pauses` (a footnote or float after a full last line) moves to aside.
   - From aside, `_resumes` (same style, fills the column) goes back to open with the held blocks after.
   - From aside, `_release` emits the paragraph and then the interruption.
   - A `Held` (figure or furniture) goes to waiting and is emitted after `_finish`.

## Surprising or easy-to-misunderstand things

- **Text is never rewritten.** Line breaks stay as `\n`, and hyphenated words are not rejoined; that is text step TP-02. Spaces between pieces of one line are inferred from geometry (`geometry.separators`, `word_space` 0.15 em).
- **`Document.content` is not the extracted `Content`.** `tag_inline_code` returns a copy with `"code"` tags on some runs (`build.py:93`).
- **The order of steps matters.** Lists come before headings, code after headings, captions before graphics. `_in_page_order` exists because earlier steps cut paragraphs that had run across pages.
- **Identity, not equality.** Much internal state is keyed by `id(element)` or `id(row)`, Python object identity, not by value.
- **Furniture is a block kind, not deleted.** A body-size line repeated on pages is a running head only with strong evidence. A smaller one needs other evidence, and a line opening with a caption label is never one.
- **Columns are counted twice.** `columns_per_page` builds the whole document and then reads each page again, leaving out captioned-figure text (#238). It is a measuring helper for tests and `sci2audio.testing`, not part of `build_document`.
- **Words and lists are English-only in places.** `section_names` covers English only (v1.0). Captions and front matter know German too, and the language guess knows only en/de.
- **The language guess counts every word**, because German papers often open with an English abstract (`language.py:7`).
- **Two-language tie means unknown.** The fallback is English (`LanguageSource.FALLBACK`).
- **Tagged and PDF paths share little.** One positioned item anywhere sends the whole document down the PDF path (`positioned`).
- **Every threshold is a setting.** None are constants, except a few regex word lists and `code._LARGER = 1.1`.
