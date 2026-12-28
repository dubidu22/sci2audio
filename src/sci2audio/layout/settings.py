"""The thresholds layout works with, passed in for each job (no global state)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LayoutSettings:
    """Every threshold the layout stage uses.

    Shares are of the page's width or height unless a comment says otherwise; "em" is the
    body font size of the document.
    """

    language: str = ""  # BCP 47 tag for the document; "" = the file's own, else a guess
    # Guessing the language from the text (D-495): German or English when at least this many
    # common words of the two are found ...
    language_words: int = 20
    # ... and one language's outnumber the other's this many to 1. Whole documents fall far
    # apart: English corpus at most 1.1 % German ones, German papers at least 89.8 % (#219).
    language_ratio: float = 3.0
    # A text with fewer common words is German or English when it has at least this many of
    # that language's and none of the other's: a short pasted text says enough (#1511).
    language_alone: int = 8
    body_size: float = 10.0  # points: the body size to assume when the file has no sizes
    row_overlap: float = 0.5  # boxes on one row overlap by this share of the lower one

    # Furniture
    edge_band: float = 0.1  # top and bottom share of a page that holds heads and page numbers
    footer_band: float = 0.06  # bottom share where venue and licence lines stand
    margin_band: float = 0.12  # left and right share where side stamps stand
    repeat_pages: int = 2  # an edge line on this many pages is a running head (body size: below)
    head_drift: float = 0.5  # em: ... at the same height on each of them, give or take this
    head_size: float = 1.05  # ... and set no larger than this times the body size
    small: float = 0.95  # an edge line set smaller than this times the body size, or ...
    apart: float = 1.0  # em: ... with this much white between it and the body, is furniture
    # A body-size edge line apart from the body is a running head only when its text repeats
    # word for word (numbers too) and running heads at its height cover most pages (#33).
    # A smaller one at the top of the page needs smaller lines apart from the body at its
    # height on as many pages, or, apart itself, its exact text on `head_share` of them (#156).
    head_pages: int = 3  # ... they stand on at least this many pages ...
    head_share: float = 0.5  # ... and on at least this share of the document's pages
    # em: a smaller line at the top with this much white under it, less than `apart`, is a
    # running head when its exact text stands at its height on as many pages (#2098). eLife's
    # head has 0.72 to 0.82 em, the corpus's continued table headers 0.17 em.
    head_white: float = 0.5
    # a licence at the foot of page 1 (#2850): at most this many lines, with more than this
    licence_lines: int = 4
    licence_gap: float = 0.5  # em: ... of white above them, and less between them
    title_length: int = 300  # letters: a longer text in large type on page 1 is no title (#2849)
    graphic_clear: float = 1.0  # em: a page number has no graphic this close (not an axis tick)
    stamp_ratio: float = 3.0  # a side stamp is this many times taller than wide, ...
    stamp_height: float = 0.25  # ... at least this share of the page tall ...
    stamp_letters: int = 8  # ... and holds at least this many characters
    edge_share: float = 0.05  # share of lines left out on each side to find the text's edges
    line_numbers: int = 5  # this many bare numbers beside the text are line numbers
    contents_reach: float = 2.0  # em: a contents entry's page number ends this close to the edge
    contents_rows: int = 4  # rows an entry with its page number at the left edge may run on (#529)

    # Columns and reading order
    text_share: float = 0.1  # share of lines left out on each side to find the text area
    wide: float = 0.55  # an item wider than this share of the text may span columns
    gutter: float = 0.8  # em: the narrowest white strip between two columns
    gutter_crossings: float = 0.1  # share of the narrow items that may cross a gutter
    column_items: int = 5  # a column holds at least this many items ...
    column_width: float = 0.25  # ... and this share of the text's width (not a margin of numbers)
    frame_items: int = 1  # a wide graphic around this many items is a frame or background
    figure_reach: float = 2.0  # points: pictures and drawings this close form one figure
    column_snap: float = 1.0  # em: column edges this close in two bands are one column's
    column_spread: float = 0.25  # a column reaches as far as this share of its lines do
    column_depth: int = 3  # columns of running text are looked for inside a column found,
    #                        and inside those, down to this many levels (1: the page's own
    #                        columns only; #32)
    row_white: float = 2.0  # line pitches: white this tall under a row of side-by-side
    #                         columns (authors) ends their band (#1978)
    running_words: float = 2.5  # a column set ragged right inside a column is running text
    #                             if its lines hold this many words on average (German
    #                             ones are long: under 3 a line in a narrow column) ... (#865)
    running_letters: float = 0.8  # ... and this share of them are words of letters, not
    #                               numbers or code (a table's cells: fewer of either)

    # Counting a page's columns
    column_text: float = 0.2  # a band counts if it holds this share of the page's text ...
    column_fill: float = 0.5  # ... and a column has this share of its letters in full lines
    full_line: float = 0.8  # a line this wide of its column fills it
    one_half: float = 0.9  # a page with this share of its lines in one half of the text area
    one_half_slack: float = 0.1  # (lines may reach this share of the text width past the middle)
    #                               follows the document's columns

    # Paragraphs
    size_change: float = 0.08  # lines whose sizes differ by this share are in different styles
    bold_share: float = 0.8  # a line with this share of its letters bold is set in bold
    short_line: float = 1.5  # em: a line ending this far before its text's edge ends a paragraph
    fill_slack: float = 0.7  # em: a line starting and ending this close to its column's edges
    #                           fills it (running text)
    align: float = 0.3  # em: lines ending this close together share an edge
    indent: float = 0.7  # em: a line starting this much further in than the lines before it
    drop_capital: float = 2.0  # em: a single letter this large at a paragraph's start is a
    #                            drop capital if its box reaches down beside the next lines
    paragraph_space: float = 0.4  # em: this much more white than the usual line spacing
    #                                between two lines ends a paragraph
    line_pitch: float = 1.2  # sizes: the line pitch to assume when no two lines show it
    same_size: float = 0.01  # lines whose sizes differ by less than this share are the same
    #                          size (to measure the line pitch, and in heading styles)

    # Joining the pieces of one printed line (#36, D-274 to D-280)
    word_space: float = 0.15  # em: white this wide after a line's letters before its next
    #                           piece is a space (extraction's SPACE, D-275)
    stack_reach: float = 2.0  # em: a piece starting further back than this under the
    #                           letters before it is out of its place and keeps a space (D-277)
    line_gap: float = 1.0  # em of the letters after it: white narrower than this after a
    #                        smaller script stacked back under the letters before it is a
    #                        word space, never white between cells: extraction ends a line
    #                        only at a gap this wide (its LINE_GAP, #27), so it cut the line
    #                        at the script's step back, not at the white (#2019)
    fraction_bar: float = 0.25  # em of the line's letter size: a drawing at most this thick
    #                             between the end of a piece and the next piece starting under
    #                             it is a fraction bar, and the denominator keeps a space (#202,
    #                             D-575; extraction's FRACTION_BAR). TeX keeps the rule's
    #                             thickness in a smaller fraction: 0.8 pt over 5 pt letters is
    #                             0.16 em (#323) ...
    fraction_reach: float = 0.6  # em: ... when both stand this close to the bar (the nearest
    #                              numerator letter; extraction's FRACTION_REACH)
    fraction_inside: float = 0.1  # em: a denominator read after its line starts this close
    #                               inside its bar's ends (#322; a word beside a brace does not)

    # Footnotes
    footnote_rule_height: float = 1.5  # points: a footnote rule is at most this thick, ...
    footnote_band: float = 0.5  # ... starts below this share of the page's height, ...
    footnote_reach: float = 2.0  # em: ... starts this close to the left edge of a column ...
    footnote_rule_width: float = 2.0  # em: ... is at least this wide ...
    footnote_rule_share: float = 0.5  # ... and at most this share of the column
    footnote_mark_rise: float = 0.1  # em: a mark in the notes' own size starts a note when
    #                                  raised this far above the text after it (#235)
    footnote_mark_gap: float = 1.0  # em: ... or, on the text's baseline, this far before
    #                                 the note's text, and printed in the text above (#457)
    footnote_size: float = 0.85  # a note under no rule is set at most this share of the
    #                              body size (#1765)

    # Tables, figures and algorithms (placeholders)
    caption_reach: float = 2.0  # em: a table or figure stands this close to its caption, ...
    float_gap: float = 1.0  # em: ... its rows and pieces this close to each other
    line_width: float = 1.0  # em: a drawing at most this thick is a line (a rule, an arrow)
    mark_height: float = 2.0  # em: a graphic no caption names at most this tall is a mark
    #                            (an icon), not a figure
    header_height: float = 5.0  # em: ... and one above all the page's text but the words in
    #                             its row (a header strip's logo) at most this tall (#2102):
    #                             eLife's logo and marks 3.6 to 3.9 em, the shortest figure
    #                             with no caption in the corpus 7.0 em (arsiwalla p16)
    plot_size: float = 4.0  # em: small markers spread at least this far both ways are a plot
    axis_reach: float = 2.0  # em: a plot's axes are drawn this close to it (R draws them 4 %
    #                          of the data's range out, #1941)
    plot_margin: float = 5.0  # em: a plot's own text lies this close around it and its axes
    #                           (R sets an axis title three lines out, in 4 to 5 em, #1941)

    # Display formulas (placeholders)
    formula_indent: float = 2.0  # em: a display line starts this far in from its column's
    #                              left edge, or further
    number_reach: float = 0.5  # em: an equation number ends this close to its column's
    #                            right edge
    # the white before a display's equation number is at least this many times as wide as a
    # gap in the line next to it that it stands over; then it is no table cell's white and
    # cuts no line (#2111). The corpus's are 10 to 32 times as wide.
    number_white: float = 3.0
    display_gap: float = 2.0  # em: a display's row opening with a sign ("≤ …", "+ …") goes
    #                           on with the rows above it this far under them (#1954)
    math_share: float = 0.4  # a display line without a number is a formula if this share of
    #                          its letters is set in a math font or is a math symbol
    # the fonts that set mathematics (names start so; a subset prefix like "ABCDEF+" is left
    # out). A font whose family ends in "Math" ("NewCMMath-Regular", "XITSMath-Bold") or whose
    # style is "Math" ("Asana-Math") sets mathematics too, listed or not (#2032); a font
    # matching neither is listed by name ("DejaVuMathTeXGyre")
    math_fonts: tuple[str, ...] = (
        "CMMI",
        "CMSY",
        "CMEX",
        "CMBSY",
        "MSAM",
        "MSBM",
        "EUFM",
        "RSFS",
        "STIXMath",
        "STIXTwoMath",
        "Symbol",
        "CambriaMath",
        "Cambria-Math",
        "LatinModernMath",
        "LibertinusMath",  # Typst and unicode-math papers (regMMD, #1943)
        "DejaVuMathTeXGyre",  # its family ends in "TeXGyre", not "Math" (#2032)
    )
    # Headings and sections
    heading_lines: int = 3  # a heading has at most this many lines ...
    heading_words: int = 20  # ... and words, ...
    heading_letters: int = 2  # ... and at least this many letters (not a bold table number)
    heading_bold: float = 0.95  # a block with this share of its main-size letters bold is bold
    heading_repeats: int = 2  # a document numbers its headings if this many have a number
    #                           (letters count if this many distinct ones do); without
    #                           numbers, a heading style is used this often
    heading_rule_gap: float = 0.5  # em: a rule under a heading starts at most this far below
    #                                its last line, ...
    heading_rule_reach: float = 1.0  # em: ... and reaches this far past its words at one end
    #                                  (#48, D-385, D-390)
    # outline titles that name the publisher's front matter, English and German (#456): such
    # an entry starts a section of its own even where no printed heading matches it
    front_matter_names: tuple[str, ...] = (
        "Cover",
        "Front Cover",
        "Imprint",
        "Copyright",
        "Contents",
        "Table of Contents",
        "Titelei",
        "Impressum",
        "Inhalt",
        "Inhaltsverzeichnis",
    )
    # whole texts of headings that may stand in any bold or larger style. English only (v1.0):
    # papers in another language need their own list, passed in with that job's settings
    section_names: tuple[str, ...] = (
        "Abstract",
        "Summary",
        "Acknowledgements",
        "Acknowledgments",
        "References",
        "Bibliography",
        "Appendix",
        "Appendices",
    )
    # the `section_names` over an abstract or a reference list, which a journal may set in a
    # smaller size than the running text: the heading rules measure the body size without
    # the text under them (#1808)
    unmeasured_names: tuple[str, ...] = ("Abstract", "References", "Bibliography")
    # whole texts of the unnumbered headings IEEE sets like its body-size Roman sections,
    # centred: found by their place only beside such sections (#1763). English only, as
    # `section_names`, which knows no German name yet
    back_matter_names: tuple[str, ...] = (
        "Acknowledgment",
        "Acknowledgments",
        "Acknowledgement",
        "Acknowledgements",
        "References",
        "Appendix",
    )
