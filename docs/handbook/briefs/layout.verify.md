## One-paragraph summary

The layout stage (`src/sci2audio/layout/`, 21 files, 7,337 lines) sits between extraction and text preparation. It takes a `Content` object: every page's text lines, pictures and vector drawings, each with its box, font and size, but with no decisions made. It returns a `Document`: a flat tuple of `Block`s in reading order, each with a kind (paragraph, heading, footnote, caption, list item, furniture, table, formula, figure, code), plus a section tree, page labels and the document's language. It decides only structure and never rewrites text. A block's text is its lines joined by `\n`, and every extracted item ends up in exactly one block. `Document.__post_init__` (`core/document.py:232-239`) refuses an unknown item, a missing item or an item used twice. One function drives it all: `build_document` (`layout/build.py:51`). PDFs go through a geometric pipeline of about 15 steps. EPUB, Markdown and plain text have no positions, so they go through a separate tag-based reader (`tagged.py`).

## Why it exists (the problem it solves, in the user's terms)

A PDF has no reading order. It stores glyphs at coordinates. Read naively, a two-column paper jumps between columns mid-sentence. It reads "Journal of Tests 2026" and the page number aloud on every page, puts footnotes in the middle of a sentence, and speaks Python code or equations letter by letter. Layout makes the audiobook follow the page the way a human reader would:

- Columns are read left, then right.
- Running heads and page numbers are marked as furniture, so a text step (TP-01) can drop them with a marked edit.
- Footnotes, figures, tables, formulas and code become their own blocks. The last four are placeholders: a short notice is spoken instead of their text (D-55, D-542).
- Paragraphs are joined across column and page breaks.
- Headings become sections (the section tree).

D-63 split this stage out of extraction on purpose. In the decision log's words, extraction "records what is in the file without deciding anything", and layout decides. `core/content.py:1-9` says the same: extraction "decides nothing about it (D-63)".

## How it works, step by step

PDF path: `build_document` in `build.py:51-100`.

0. **Choose the path.** `tagged.positioned(content)` (`tagged.py:112`) checks whether any line, picture or drawing on any page has a box. If none has, `build_tagged` reads the document from its HTML/Markdown tags (D-405) and the rest of this list is skipped.

1. **Measure the whole document.** This happens in `_Layout.__init__` (`build.py:163`):
   - `furniture.edges` returns an `Edges` value. The top and bottom bands are normally the top and bottom 10% of the paper (`edge_band`). If nothing at all is printed in the top 10% of any page, lines starting within `head_drift` (0.5 em) of the document's highest text line count as top band too (D-502). The bottom band stays the paper's (D-503).
   - `furniture.find_furniture` labels every furniture line by id: page number, running head, footer, side stamp, line number or contents.
   - `furniture.head_labels` reads page numbers printed inside running heads (#535).
   - `geometry.body_size` takes the most common run size, weighted by characters. If the file has no sizes it falls back to `settings.body_size`, 10 pt.
   - `geometry.text_area` takes the left and right text edges of the non-furniture lines, ignoring 10% of lines on each side (`text_share`).
   - `code.body_text` decides once whether the document is "typed" (more typewriter letters than others). In a typed document nothing counts as code (#794).

2. **Read each page in order.** `_Layout.read` (`build.py:178`):
   - It drops furniture lines and detects a sidebar (`_sidebar`). A sidebar is at least `column_items` = 5 lines lying wholly outside the text area, with a median size below body size. They get the role `sidebar`.
   - It groups touching or nearly touching pictures and drawings into figures with `order.figures`, which uses `order.touching`. That function is a union-find sweep, about n log n, with `figure_reach` = 2 pt.
   - It calls `order.reading_order` (`order.py:171`):
     - Elements wider than 55% of the text area (`wide`) cut the page into horizontal **bands** at their middle. A graphic that frames at least `frame_items` = 1 other element cuts at its top and bottom instead.
     - In each band, `gutters` finds vertical white strips at least 0.8 em wide (`gutter`). At most 10% of the band's items may cross a strip (`gutter_crossings`), and there must be a real column on each side: at least 5 items (`column_items`) spanning at least 25% of the text width (`column_width`). Short columns and figures standing inside a strip are handled specially (#873, #938).
     - `across` turns a display formula with an equation number, spanning a gutter and wider than `wide`, into one element (#34).
     - `_read_band` and `_read_column` read the columns left to right. Inside a column with at least 10 elements (2 × `column_items`), they look for inner columns again, but only when those are running text (`_running`: justified, or ragged right with at least 2.5 words a line, 80% of them words of letters). `column_depth` = 3 counts the page's own columns as level 1 (#32, #865).
     - `by_rows` reads a column with no inner columns top to bottom, left to right on each row.
   - It also counts the page's columns (`PageOrder.columns`, `nested`).

3. **Turn the page into units.** `_Layout.units` (`build.py:212`):
   - Furniture in the top band comes first (`Edges.band`, D-504), then the body.
   - `paragraphs.rows_of` groups the pieces of one printed line, including a fraction's denominator under a bar (#322) and marks drawn inside the line (#163).
   - `paragraphs.split_cells` keeps table cells apart when their white lines up with white in the row above or below.
   - `paragraphs.make_row` builds `rows.Row` objects.
   - Figures become `figure_text.Held` units, and so does a formula read across the page, as a FORMULA block (`_block`).
   - Then come the rest of the furniture and the items without a position.

4. **Rules about rows.** `rows.row_rules` (`rows.py:56`) measures the document's line pitch: the median step from one line to the next between rows of the same size, in units of their size (`_pitch`). From it, it builds a `RowRules`, which answers "does this row continue that paragraph?" (`continues`). A row does not continue a paragraph when:
   - its size differs by more than 8% (`size_change`);
   - `_breaks` fires: a bold change, a short line (1.5 em short), an indent (0.7 em), an outdent, or an italic change in centred or flush-right lines;
   - it is a listing or code line;
   - it starts with a run-in head (#963);
   - more white stands between the rows than the pitch plus 0.4 em (`paragraph_space`, checked through `close_by`).

   A word hyphenated over the break never ends a paragraph.

5. **Figure text.** `figure_text.figure_text` decides once which rows are a figure's labels, ticks or caption, so that they never join prose (#1548). Each row gets a `Role`: `RUNNING`, `GUTTER`, `LABEL` or `COLUMN_TOP`. A `Contingent` run is settled later by the paragraph builder.

6. **Paragraphs.** `paragraphs.Paragraphs.blocks` (`paragraphs.py:527`) is a state machine:
   - A paragraph can be set **aside** when a footnote or float interrupts it, and **resume** after the interruption.
   - Figures and furniture met while a paragraph is open **wait** until it closes.
   - A cross-page FORMULA on the same page as the open paragraph ends that paragraph instead of waiting.

7. **Footnotes.** `footnotes.find_footnotes` looks for a rule that is:
   - thin (at most 1.5 pt, `footnote_rule_height`);
   - in the lower half of the page;
   - starting within 2 em of a column's left edge;
   - at least 2 em wide and at most half the column.

   Smaller text below the rule is the column's notes, split into notes at marks (a number or a symbol such as `*`, `†`). A column whose text below the rule has a body-size line has no notes.

8. **Captions.** `captions.find_captions` makes CAPTION blocks from text like "Table 2:", "Figure 1.", "Algorithm 1" (with a bold label) and the German forms (Abbildung, Abb., Tabelle, Tab., Algorithmus, Quelltext). An algorithm's numbered lines and a listing's code lines are cut off the caption.

9. **Graphics and floats.** `graphics.find_graphics` walks outward from each caption to collect its table or figure. The result is a TABLE block for a Table/Tabelle/Tab. caption, otherwise a FIGURE block. A listing caption reads no float. Graphics no caption names are handled like this:
   - the same box on 2 or more pages (`repeat_pages`) becomes RUNNING_HEAD furniture (D-91);
   - rules only, or a mark at most 2 em tall: it joins the text line whose box holds it, else the footnote just below it, else the block read before it (D-90, D-329);
   - anything else becomes a FIGURE that takes no text except labels read into it (D-92, #1552).

10. **Formulas.** `formulas.find_formulas` makes a FORMULA from either of two shapes:
    - an equation number "(N)" ending within 0.5 em of the column's right edge (`number_reach`);
    - an unnumbered chain indented at least 2 em (`formula_indent`), with at least 40% of its letters in a math font or math symbols (`math_share`) and one line at body size.

    The formula stands in place and cuts the paragraph around it (D-93).

11. **Lists.** `lists.find_lists` turns at least two blocks in a row, with markers of one style in sequence, into LIST_ITEMs. A block holding several marker lines is cut into one block per item.

12. **Page order repair.** `build._in_page_order` (D-434, #196): a block that waited behind a paragraph running onto the next page moves back next to its own page.

13. **Headings and sections.** `headings.find_headings` finds short blocks that are bold or larger. It reads numbered levels (Arabic, Roman/IEEE, letters, "1)"), a rule drawn under a heading (#48) and the PDF outline as a second signal (D-270 to D-272), then builds the tree with `section_tree`.

14. `graphics.link_captions` sets each caption's `describes` index.

15. `code.find_code` joins runs of paragraphs made only of monospace lines into CODE blocks, including across a page break (#283). It also links listing captions to their CODE block.

16. `language.choose_language` picks the document's language.

17. `inline_code.tag_inline_code` adds the run tag `"code"` to typewriter runs inside prose (#879). It returns a new `Content`.

The `Document` is built at `build.py:92`. Its only caller in the app is `app/job.py:345`: `build_document(content, LayoutSettings(language=settings.language))`. `sci2audio.testing` (`testing/labels.py`) also calls it.

## Key concepts

- **Element** (`order.py:42`): one thing to put in order. It is one text line, one figure (a group of graphics) or one formula read across the page (its lines).
- **Band, gutter, column** (`order.py`):
  - A band is a horizontal strip between wide items.
  - A gutter is a vertical white strip inside a band.
  - A column is what lies between gutters.
  - The cutting recurses inside columns (#32, D-67).
- **Row** (`rows.py:39`): one printed line, made of pieces (extraction splits lines at wide gaps, #27). It also holds its column's `left` and `right`, the page, the size, a bold flag and any fraction `bars`.
- **Held and Unit** (`figure_text.py:46-62`):
  - A Held is a block that is never joined: a figure, furniture, a cross-page formula or a line without a position.
  - It carries an `inline` flag for marks drawn inside a line (#163).
  - `Unit = Row | Held`.
- **Furniture** (`furniture.py`, `core.FurnitureRole`): text that belongs to the page rather than the reading. It still becomes a block, so nothing is lost. Text step TP-01 removes it later with a marked edit.
- **Placeholder** (`PLACEHOLDER_KINDS`, `core/document.py:39`): TABLE, FORMULA, FIGURE and CODE. A short notice is read instead of their text.
- **Label** (`Block.label`): the printed identifier, such as "2.1", "*", "Table 2", "16a" or "(a)".
  - Only headings, footnotes, captions, formulas and list items carry one (`LABELLED_KINDS`).
  - It must appear in the block's text (`document.py:113`).
  - In GLOSSARY.md, "Label" also means a gutter figure's text row read into the figure's block. These are two different meanings.
- **Part** (`document.py:69`): `(item id, start offset)`. It links every character range back to an extracted line or graphic, for read-along.
- **Body size and em**: the most common character size. Every threshold given in "em" is multiplied by it (`settings.py:10-14`).
- **Typed document** (`code.BodyText`, #794): if most letters are typewriter type, nothing is treated as code, so a typed memo is still read.
- **Running text and figure text** (GLOSSARY.md): running text is the rows the paragraph builder joins. Figure text is a figure's labels, ticks and caption rows, decided before any joining.
- **Contingent run** (`figure_text.Contingent`, GLOSSARY.md): a gutter figure's rows after a row that ends no sentence. Whether they are figure text is settled only when the paragraph builder reaches them (#958).

## Module map

| path (`src/sci2audio/layout/`) | lines | role |
|---|---|---|
| `__init__.py` | 15 | exports `build_document`, `LayoutSettings`, `guess_language`, `COMMON_WORDS` |
| `build.py` | 321 | orchestrator: `build_document`, `columns_per_page`, `_Layout`, `_in_page_order` |
| `settings.py` | 188 | `LayoutSettings`: 80 fields in one frozen dataclass (thresholds, plus the job's `language` and three name lists), passed per job (no global state) |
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
| `maths.py` | 47 | equation-number regexes (`number_alone`, `number_at_end`, `number_tagged` for TeX `\tag`), `math_letters` share |
| `lists.py` | 190 | list markers in sequence, LIST_ITEM blocks |
| `headings.py` | 701 | heading detection, numbering (Arabic, Roman, letter, "1)"), outline, front matter, `section_tree` |
| `code.py` | 273 | monospace detection, `BodyText`, CODE blocks, listing captions |
| `inline_code.py` | 107 | tags typewriter runs in prose with `"code"` |
| `split.py` | 115 | cutting blocks at line starts, `read_rows` for placeholder text |
| `tagged.py` | 514 | the separate path for EPUB, Markdown and text (by tags) |
| `language.py` | 93 | function-word language guess, `choose_language` |

Core types used: `core/content.py` (306 lines, the input) and `core/document.py` (283 lines, the output).

## Data shapes

**Input**, `Content` (`core/content.py:248`):

- `Content`: `source: Source(name, format, sha256, encoding, encoding_guessed)`, `pages: tuple[Page]`, `metadata: Metadata(title, authors, date, identifier, language)`, `outline: tuple[OutlineEntry(title, level, page, item)]`.
- `Page`: `number`, `lines`, `pictures`, `drawings`, `width`, `height`, `order` (filled only where items have no position, as in EPUB and Markdown; empty for PDF), `unmapped`, `recovered`, `stated_label`.
- `TextLine`: `id`, `runs`, `box`.
- `TextRun`: `text`, `font`, `size`, `bold`, `italic`, `box`, `tags`.
- `Picture`: `id`, `box`, `alt`, `ref`.
- `Drawing`: `id`, `box`.
- `Box`: `x0`, `y0`, `x1`, `y1`, in points, measured from the top left.

**Output**, `Document` (`core/document.py:213`):

- `Document`: `content`, `language`, `blocks`, `sections`, `page_labels`, `language_source` (`setting`, `file`, `text` or `fallback`), `language_guess: LanguageGuess(language, words, german, english)`.
- `Block`: `kind`, `text`, `parts: tuple[Part(item, start)]`, `describes` (a caption's index of its placeholder), `role`, `label`. The `role` is a `FurnitureRole`: `page-number`, `running-head`, `footer`, `side-stamp`, `line-number`, `contents` or `sidebar`.
- `Section`: `title`, `level`, `start`, `end` (a block range), `children`, `publisher`.

**Internal shapes:**

- `Element(box, line, graphics, lines)`
- `PageOrder(ordered, columns, sides, nested)`
- `Row(pieces, box, left, right, page, size, bold, bars)`
- `Held(block, page, inline, box, graphics)`
- `RowRules(settings, rows, pitch, body, typed, earlier, later)`
- `BodyText(typed, size)`
- `furniture.Edges(settings, first_row)`
- `graphics.Links(named)`

**Truth files** (`tests/corpus/truth/*.toml`): 13 TOML files plus a README. Eight are for the PDF papers; the rest are for the EPUB, Markdown and text samples. The keys include `pages`, `columns`, `nested_columns`, `headings [{level, text}]`, `furniture [{kind, pages, text}]`, `footnotes`, `tables`, `figures`, `algorithms`, `formula_numbers`, `unnumbered_formulas` and `code_blocks` (see `joss2021-waskom-seaborn.toml`).

## Concrete examples

1. **Captions** (`tests/unit/test_layout_captions.py:67`).
   - Input lines `"Table 2: Results on the test set."` and `"Figure 1. A plot of the data."`.
   - They give CAPTION blocks `("Table 2", "Table 2: Results on the test set.")` and `("Figure 1", "Figure 1. A plot of the data.")`.
   - `"Listing 1 shows the loop."` gives no caption, because it is running text (line 116).
2. **Numbered list in one block** (also in `test_layout_captions.py:187`).
   - `"1. First Party Collection"`, `"2. Third Party Sharing"` and `"3. User Choice"` are set as one paragraph.
   - They are cut into LIST_ITEMs `("1.", "1. First Party Collection")`, `("2.", "2. Third Party Sharing")` and `("3.", "3. User Choice")`.
   - `"1. Only this line is numbered."` alone gives `[]`, because a list needs at least two items (line 232).
3. **Footnotes** (`test_layout_footnotes.py:59`).
   - Rows below a rule, `"1" " The first note,"`, `"going on."` and `"2" " The second note."`, give `("1", "1 The first note,\ngoing on.")` and `("2", "2 The second note.")`.
   - A note cut at wide gaps (`"3" " A note set"`, `"with wide gaps"`, `"in it."`) gives `("3", "3 A note set with wide gaps in it.")` (#37).
4. **Formulas** (`test_layout_formulas.py:52`).
   - A math line `"x = y + z"` plus a separate line `"(1)"` at the right edge gives the FORMULA `("1", "x = y + z (1)")`.
   - The paragraphs before and after it stay separate.
   - `"(16a)"` gives the label `"16a"`.
5. **Running heads** (`test_layout.py:656`).
   - `"Journal of Tests 2026"` at y 30 and page numbers at y 770 on 3 pages give the furniture roles `["running-head", "page-number"] * 3` and `page_labels == ("1", "2", "3")`.
   - The same text quoted mid-page on page 2 stays a PARAGRAPH.
6. **Language** (`test_layout_language.py:89`).
   - `"Der Hund und die Katze. The dog and the cat. 42 x2"` gives `(words, german, english) == (11, 3, 3)`; "x2" counts as the word "x".
   - The language is `""`: six common words are far below 20, and the two languages are even.
7. **Inline code** (`test_layout_inline_code.py:38`).
   - Runs `"Write the rule"` (Times), `" x => x + 1"` (Courier) and `" as shown."` (Times).
   - They give one PARAGRAPH `"Write the rule x => x + 1 as shown."`, with only `" x => x + 1"` tagged `code`.
8. **Tagged path** (`test_layout_tagged.py:103`).
   - Input: `"Roses are red,"` (p), `"violets blue;"` (p, br), an image, then `"sugar is sweet"` (p, br).
   - Output: `("paragraph", "Roses are red,\nviolets blue;")`, `("figure", "")` and `("paragraph", "sugar is sweet")`. A `br` line does not continue across a picture.
9. **Page labels** (`furniture.page_label` docstring): "39" comes from `"- 39 -"` or `"Page 39 of 40"`.

## Numbers

- **Source:** 21 `.py` files, 7,337 lines (`wc -l src/sci2audio/layout/*.py`). The largest are `paragraphs.py` (753), `graphics.py` (752), `order.py` (705) and `headings.py` (701).
- **Functions and methods:** 370 (`grep -c "^def \|^    def "`, summed).
- **Settings:** 80 fields in `LayoutSettings`, counted by parsing `settings.py` with `ast` (`AnnAssign`). They include `language`, a fallback `body_size`, 14 math font prefixes, 10 front-matter names and 8 English section names.
- **Cited reasons:** 91 distinct issue numbers (`#NN`) and 61 distinct D-numbers in the layout source (`grep -ohE`, unique).
- **Tests:** 21 `tests/unit/test_layout*.py` files with 13,386 lines and 671 test functions. A parametrized test counts once. The biggest are `test_layout.py` (118 tests) and `test_layout_headings.py` (99).
- **Corpus:** 8 PDF papers in `tests/corpus/papers`, and 13 truth TOML files (plus a README) in `tests/corpus/truth`.
- **History:** 69 commits touch `src/sci2audio/layout`. The first is dated 2026-11-12 (`git log`).

## Design decisions and their reasons

- **D-63:** layout is its own stage between extraction and text preparation. Extraction records without deciding. The pipeline is `extraction → layout → textprep → voices → output`.
- **D-46, D-63 and import-linter** (`pyproject.toml:231-240`): D-46 made the app a layered modular monolith. The layers contract puts layout in the same layer as the other four stages, as independent siblings, so it may import only `sci2audio.core`.
- **D-67:** the three-PR plan for layout. Columns come from white gutters, cut recursively. Paragraphs are joined across column and page breaks, and pieces of one line are joined again so that extraction stays recording-only.
- **D-55 and D-542:** formulas are skipped with a short spoken notice (D-55). D-542 made code blocks placeholders too, after Colin's v1.0.0 listening test: "python code is read, but … it should not be read, but instead be referenced".
- **D-88 to D-92:** floats are walked from captions.
  - D-88 split layout PR D into graphics (D1) and formulas (D2).
  - D-89: nowak's Figure 1 holds two algorithms and is one block, named by three captions.
  - D-90: a lone rule joins the block read before it.
  - D-91: a graphic with the same box on at least `repeat_pages` pages is running-head furniture.
  - D-92 revised D-88 to D-91; for example, an uncaptioned figure takes no text.
- **D-93:** a formula stands in place and cuts its paragraph.
- **D-322 to D-327:** a body-size running head needs the same exact text, numbers included, at the same height, with heads at that height on at least `head_pages` = 3 pages and on half the pages (D-324). A smaller one keeps the shape rule (D-326).
- **D-502 to D-504:** running heads in a small type area. D-502 extends the top band to the first text row, D-503 keeps the bottom band, and D-504 makes one band function (`Edges.band`).
- **D-405:** documents without positions are read from their tags.
- **D-434:** blocks stay in page order after a paragraph is cut.
- **D-494 to D-496:** the document's language.
  - D-494 adds the `language_source` and `language_guess` fields.
  - D-495 adds the function-word guess: one language must outnumber the other 3:1, with at least 20 common words of the two.
  - D-496 lets a clear guess override a contradicting English or German file tag.
  - The job's setting always wins.
- **D-506 and #235:** English and German caption names are used for every document.
- **#794:** one `body_text` judgement is shared by paragraphs, captions, lists, `find_code` and inline code.
- **#1548:** figure text is decided before rows are joined.
- **#1552:** figure labels are passed to graphics (`FigureText.label_items`).

## Diagram ideas

1. **Pipeline.**
   - `Content` → positioned? If no: `build_tagged` → `Document`.
   - If yes: `_Layout(edges, find_furniture, head_labels, body_size, text_area, body_text)` → per page `read` (`reading_order`) → `units` (`Row`/`Held`) → `row_rules` → `figure_text` → `Paragraphs.blocks` → `find_footnotes` → `find_captions` → `find_graphics` → `find_formulas` → `find_lists` → `_in_page_order` → `find_headings` → `link_captions` → `find_code` → `choose_language` → `tag_inline_code` → `Document`.
2. **Page geometry.** Draw a page rectangle:
   - The top band (10% of the height) holds the running head; the bottom band holds the page number.
   - A wide title (wider than 55% of the text area) cuts band A at its middle.
   - Two columns are separated by a gutter at least 0.8 em of white.
   - A wide figure cuts band B at its middle.
   - A footnote rule sits in the lower half at a column's left edge, with notes below it.
   - Number the reading order 1 to N on the elements, and show an inner two-column block being read recursively.
3. **Content to Document mapping.**
   - On the left: `TextLine` ids (p1-l1 …) with boxes and runs.
   - On the right: Blocks, each with `Part(item, start)` arrows back to the line ids.
   - Furniture lines point into a FURNITURE block, and a figure's drawings into a FIGURE block.
   - Note: "every item in exactly one block".
4. **Paragraph state machine.** States are `open`, `aside` (with `held`) and `waiting`.
   - From open, a row that `continues` stays in open.
   - From open, `_pauses` moves to aside. It fires when the paragraph has at least 2 rows, its last row fills the column, is not bold and ends no sentence, and the next row interrupts it after a figure or at a column or page break.
   - From aside, `_resumes` goes back to open, with the held blocks after it. It needs a row in the same style that fills its column, on the same page or the next, after an interruption that held a figure or smaller letters.
   - From aside, `_release` emits the paragraph and then the interruption.
   - A `Held` (figure or furniture) goes to waiting and is emitted after `_finish`. A FORMULA on the same page ends the open paragraph instead.

## Surprising or easy-to-misunderstand things

- **Text is never rewritten.** Line breaks stay as `\n`, and hyphenated words are not rejoined; that is text step TP-02. Spaces between pieces of one line are inferred from geometry (`geometry.separators`, `word_space` 0.15 em).
- **`Document.content` is not the extracted `Content`.** On the PDF path, `tag_inline_code` returns a copy with `"code"` tags on some runs (`build.py:93`). On the tagged path, code runs inside a note lose their `pre` tag.
- **The order of steps matters.** Captions come before graphics, lists before headings, and code after headings. `_in_page_order` exists because later steps cut paragraphs that had run across pages.
- **Identity, not equality.** Much internal state is keyed by `id(element)` or `id(row)`, which is Python object identity, not value.
- **Furniture is a block kind, not deleted.** A body-size line repeated on pages is a running head only with strong evidence. A smaller one needs other evidence, and a line opening with a caption label is never one.
- **Columns are counted twice.** `columns_per_page` builds the whole document, then reads each page again, leaving out the text of captioned figures (#238). It is a measuring helper for tests and `sci2audio.testing`, not part of `build_document`.
- **Some word lists are English-only.** `section_names` covers English only (v1.0). Captions, front-matter names and the contents title know German too, and the language guess knows only en and de.
- **The language guess counts every word**, because German papers often open with an English abstract (`language.py:7`).
- **An unclear guess means unknown.** The guess is `""` when there are fewer than 20 common words or neither language reaches 3:1. With no setting and no file language, the result is then English (`LanguageSource.FALLBACK`).
- **The tagged and PDF paths share little.** One positioned item anywhere sends the whole document down the PDF path (`positioned`).
- **Almost every threshold is a setting.** A few small fixed numbers are not:
  - `code._LARGER = 1.1`;
  - the fraction-bar shape test (at least 3 times as long as thick, `geometry.py`);
  - at least 3 dots for a plot (`graphics.py:483`);
  - at least 3 places for an aligned edge (`rows.py`);
  - `2 * column_items` before a column is cut again (`order.py`).

  Regex word lists are also fixed.

## Corrections made

- The Document check is at `core/document.py:232-239` (counting, then unknown, missing and doubled items), not 236-239.
- The D-63 quote "records … without deciding anything" comes from the decision log (`governance/kb/decision-log.md`, D-63), not from `core/content.py:1-9`, which says "decides nothing". Corrected the attribution.
- `furniture.edges`: the bottom band is always the paper's 10%. Only the top band can extend to the first text row (D-502, D-503). Added this.
- Added the 10 pt fallback for `body_size` and that `text_area` uses non-furniture lines.
- "Typed" means more typewriter letters than others; made this exact.
- Sidebar: the lines lie wholly outside the text area, and the threshold is the `column_items` setting. Added the role name.
- Reading order: added that frames cut at their top and bottom (`frame_items`), that the 25% column width is of the text width, and that the 10% crossings are of the band's items.
- `column_depth` = 3 counts the page's own columns as level 1, and inner cutting needs at least 2 × `column_items` elements. "Running text" now gives its ragged-right thresholds. `by_rows` reads a column with no inner columns; it does not read "leftovers".
- Line pitch is the median of min(top step, bottom step) between same-size rows, in units of size, not a "baseline step". The white-space test is `close_by` inside `continues`, not `_breaks`. Added the 8% size change, the italic rule and the hyphen exception.
- `units`: a cross-page formula also becomes a Held FORMULA unit (`_block`). Added it to step 3 and to the Held concept.
- Paragraph state machine: added the FORMULA exception in `_hold` and the exact `_pauses`/`_resumes` conditions.
- Footnotes: the rule starts within `footnote_reach` (2 em) of a column's left edge. Added the "a body-size line below means no notes" rule and the mark set.
- Graphics: an uncaptioned mark joins the containing text line, else the footnote below, else the block before (D-90, D-329). Not "a neighbouring block".
- Formulas: added the number reach (0.5 em), the indent (2 em) and the body-size-line condition for unnumbered chains.
- Headings: added the heading rule (#48) and D-270 to D-272 for the outline. `find_code` also links listing captions and joins across page breaks (#283).
- Added `testing/labels.py` as a second (non-app) caller of `build_document`.
- Element is at `order.py:42` (the decorator is at 41). `settings.py` "em" lines are 10-14.
- Settings: the 80 fields include `language`, `body_size` and three name lists, so they are not all thresholds. Reworded.
- `maths.py`: added `number_tagged` (TeX `\tag`).
- Label: limited it to `LABELLED_KINDS` and noted that GLOSSARY.md's "Label" means a different thing. Added the GLOSSARY "Running text" and "Figure text" concepts.
- Truth files: there are 13 TOML files plus a README, not 14 truth files, and they cover the EPUB, Markdown and text samples too. Added `unnumbered_formulas`.
- Examples: the numbered-list example is in `test_layout_captions.py` (lines 187 and 232). Added source line numbers for the other examples. In example 6, the reason for `""` is mainly too few common words (6 is less than 20).
- Numbers: reordered the largest files by size (paragraphs 753 is the largest, not order 705).
- D-46 is "layered modular monolith". The import contract cites D-46 and D-63, and the stages are independent siblings. D-55 is "skip with a notice", extended by D-542; the quote is now fuller.
- D-88 is the D1/D2 split, not a float-walking rule itself. D-91 is "same box on at least `repeat_pages` pages", not "every page". Added D-324 and D-326 detail.
- D-494 adds the core fields. D-495's "at least 20" counts common words, not words.
- "Two-language tie means unknown" was too narrow: the guess is `""` whenever there are fewer than 20 common words or neither language reaches 3:1. English is used only when no setting and no file language exist.
- `#794`'s shared judgement is also used by lists and inline code.
- "Every threshold is a setting, except `_LARGER`" was wrong. Listed the other literal thresholds found (`geometry.py` 3× bar shape, `graphics.py:483` dots ≥ 3, `rows.py` 3 places, `order.py` 2 × `column_items`).
- `Document.content` on the tagged path also differs slightly (pre tags in notes). Added this.
