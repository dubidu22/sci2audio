"""Layout of documents without positions, read from their tags (#75, D-405 to D-418)."""

from dataclasses import dataclass

import pytest
from core_strategies import outlines
from epub_maker import make_epub
from hypothesis import given
from hypothesis import strategies as st

from sci2audio.core import (
    BlockKind,
    Box,
    Content,
    Document,
    FurnitureRole,
    Metadata,
    OutlineEntry,
    Page,
    Picture,
    Source,
    SourceFormat,
    TextLine,
    TextRun,
)
from sci2audio.extraction.epub import read_epub
from sci2audio.extraction.text import read_text
from sci2audio.layout import LayoutSettings, build_document
from sci2audio.layout.tagged import positioned
from sci2audio.textprep import BUILT_IN_STEPS, StepContext, run_steps, spoken_text

P = ("p",)
NOTES = ("section", "role:doc-endnotes", "ol")


@dataclass(frozen=True)
class Img:
    alt: str = ""


def line(text: str, *tags: str) -> tuple[TextRun, ...]:
    return (TextRun(text, tags=tags),)


def runs(*pieces: tuple[str, tuple[str, ...]]) -> tuple[TextRun, ...]:
    return tuple(TextRun(text, tags=tags) for text, tags in pieces)


def content(*pages: list, outline: tuple[OutlineEntry, ...] = (), title: str = "") -> Content:
    """Pages of lines (tuples of runs) and pictures (`Img`), in the order given."""
    built = []
    for number, items in enumerate(pages, 1):
        lines, pictures, order = [], [], []
        for item in items:
            if isinstance(item, Img):
                pictures.append(Picture(f"p{number}-i{len(pictures) + 1}", alt=item.alt))
                order.append(pictures[-1].id)
            else:
                lines.append(TextLine(f"p{number}-l{len(lines) + 1}", item))
                order.append(lines[-1].id)
        built.append(Page(number, tuple(lines), tuple(pictures), order=tuple(order)))
    return Content(
        Source("book.epub", SourceFormat.EPUB),
        tuple(built),
        Metadata(title=title),
        outline=outline,
    )


def kinds(doc: Document) -> list[tuple[str, str]]:
    return [(block.kind.value, block.text) for block in doc.blocks]


def tree(doc: Document) -> list[tuple[str, int, int]]:
    def walk(sections: tuple) -> list:
        return [x for s in sections for x in [(s.title, s.level, s.start), *walk(s.children)]]

    return walk(doc.sections)


# ---- routing (D-405) ------------------------------------------------------------------


def test_content_with_any_box_is_read_by_positions() -> None:
    plain = content([line("Methods", "h2")])
    assert not positioned(plain)
    boxed = Content(
        plain.source,
        (Page(1, plain.pages[0].lines, (Picture("i", Box(0, 0, 10, 10)),)),),
    )
    assert positioned(boxed)
    # by positions, a line without a box is a paragraph whatever its tags (as before #75)
    assert kinds(build_document(boxed))[0] == ("paragraph", "Methods")
    assert kinds(build_document(plain)) == [("heading", "Methods")]


def test_language_comes_from_settings_then_file_then_english() -> None:
    found = content([line("x", "p")])
    assert build_document(found).language == "en"
    assert build_document(found, LayoutSettings(language="de")).language == "de"


# ---- elements -------------------------------------------------------------------------


def test_a_line_after_a_br_continues_its_element_unless_a_picture_stands_between() -> None:
    doc = build_document(
        content(
            [
                line("Roses are red,", "p"),
                line("violets blue;", "p", "br"),
                Img(),
                line("sugar is sweet", "p", "br"),
            ]
        )
    )
    assert kinds(doc) == [
        ("paragraph", "Roses are red,\nviolets blue;"),
        ("figure", ""),
        ("paragraph", "sugar is sweet"),
    ]
    assert [p.start for p in doc.blocks[0].parts] == [0, len("Roses are red,\n")]


def test_inline_markup_does_not_change_the_kind_but_a_whole_line_does() -> None:
    doc = build_document(
        content(
            [
                runs(("Text with ", P), ("x^2", ("p", "span", "role:math")), (".", P)),
                runs(("emphasis", ("p", "em")), (" first", P)),
                line("x = y (3)", "div", "role:math"),
                line("Heading in a link", "h2", "a", "link:p1-l1"),
            ]
        )
    )
    assert [b.kind for b in doc.blocks] == [
        BlockKind.PARAGRAPH,
        BlockKind.PARAGRAPH,
        BlockKind.FORMULA,
        BlockKind.HEADING,
    ]
    assert doc.blocks[2].label == "3"


def test_code_is_a_code_block_and_quotes_are_paragraphs_keeping_their_lines() -> None:
    """A `pre` holding `code` is CODE (D-544); a `pre` alone (a poem, an address) and a
    quote are paragraphs keeping their lines; inline code leaves its paragraph one."""
    doc = build_document(
        content(
            [
                line("def f():", "pre", "code"),
                line("    return 1", "pre", "code", "br"),
                line("A quote.", "blockquote", "p"),
                line("Roses are red,", "pre"),
                line("  violets are blue.", "pre", "br"),
                runs(("Call ", P), ("f()", ("p", "code")), (" twice.", P)),
            ]
        )
    )
    assert kinds(doc) == [
        ("code", "def f():\n    return 1"),
        ("paragraph", "A quote."),
        ("paragraph", "Roses are red,\n  violets are blue."),
        ("paragraph", "Call f() twice."),
    ]
    assert doc.blocks[0].is_placeholder


NOTE = ("aside", "epub:footnote")
CODE_IN_NOTE = [
    pytest.param([("x => 2**3", 1), ("After it.", 0)], "x => 2**3 After it.", id="first"),
    pytest.param(
        [("Before.", 0), ("x => 2**3", 1), ("After it.", 0)],
        "Before. x => 2**3 After it.",
        id="middle",
    ),
    pytest.param([("Before.", 0), ("x => 2**3", 1)], "Before. x => 2**3", id="last"),
    pytest.param(
        [("Before.", 0), ("x => 2**3", 1), ("Mid.", 0), ("a <=> b", 1)],
        "Before. x => 2**3 Mid. a <=> b",
        id="two",
    ),
    pytest.param([("x => 2**3", 1)], "x => 2**3", id="only"),
]


def note_lines(parts: list[tuple[str, int]]) -> list:
    return [line(text, *NOTE, *(("pre", "code") if code else ("p",))) for text, code in parts]


@pytest.mark.parametrize(("parts", "read"), CODE_IN_NOTE)
def test_a_code_block_inside_a_note_leaves_the_note_whole_and_is_read_as_printed(
    parts: list[tuple[str, int]], read: str
) -> None:
    """#890: the note stays one FOOTNOTE block, so its mark, number and place still work;
    the text of its `pre>code` is read as printed, as inline code is (#854), the prose of
    the note as words."""
    mark = runs(("A claim.", P), ("1", ("p", "a", "role:doc-noteref", "link:p1-l2")))
    doc = build_document(content([mark, *note_lines(parts), line("Next sentence.", "p")]))
    assert [b.kind for b in doc.blocks] == [
        BlockKind.PARAGRAPH,
        BlockKind.FOOTNOTE,
        BlockKind.PARAGRAPH,
    ]
    run = run_steps(doc, StepContext("en"), BUILT_IN_STEPS, strict=True)
    assert not run.problems
    assert spoken_text(run.script()) == f"A claim. Footnote 1. {read} Next sentence."


def test_the_text_steps_still_read_the_prose_of_a_note_that_holds_code() -> None:
    mark = runs(("A claim.", P), ("1", ("p", "a", "role:doc-noteref", "link:p1-l2")))
    parts = [("The rule A => B holds:", 0), ("x => 2**3", 1)]
    doc = build_document(content([mark, *note_lines(parts)]))
    run = run_steps(doc, StepContext("en"), BUILT_IN_STEPS, strict=True)
    assert "The rule A implies B holds: x => 2**3" in spoken_text(run.script())


def test_a_listing_figcaption_names_its_code_block() -> None:
    """#281: a figure holding a code block and a "Listing 1: ..." figcaption."""
    doc = build_document(
        content(
            [
                line("def f():", "figure", "pre", "code"),
                line("    return 1", "figure", "pre", "code", "br"),
                line("Listing 1: A function.", "figure", "figcaption"),
            ]
        )
    )
    assert [(b.kind.value, b.label, b.describes) for b in doc.blocks] == [
        ("code", "", None),
        ("caption", "Listing 1", 0),
    ]


def test_hidden_text_contents_and_page_breaks_are_furniture() -> None:
    doc = build_document(
        content(
            [
                line("not shown", "p", "hidden"),
                line("for eyes only", "span", "aria-hidden"),
                line("Contents", "nav", "epub:toc", "h2"),
                line("Chapter 1", "nav", "epub:toc", "ol", "li", "a", "link:p1"),
                line("xii", "span", "epub:pagebreak"),
                line("Text.", "p"),
            ]
        )
    )
    assert [(b.kind, b.role) for b in doc.blocks] == [
        (BlockKind.FURNITURE, None),
        (BlockKind.FURNITURE, None),
        (BlockKind.FURNITURE, FurnitureRole.CONTENTS),
        (BlockKind.FURNITURE, FurnitureRole.PAGE_NUMBER),
        (BlockKind.PARAGRAPH, None),
    ]
    assert doc.blocks[2].text == "Contents\nChapter 1"  # one table of contents
    assert doc.sections == ()  # its heading is furniture, not a section


# ---- notes (D-406, D-414) -------------------------------------------------------------


def test_notes_are_one_footnote_each_where_the_file_puts_them() -> None:
    doc = build_document(
        content(
            [
                runs(("Cited.", P), ("1", ("p", "a", "role:doc-noteref", "link:p1-l4"))),
                line("More text.", "p"),
                line("Notes", *NOTES[:2], "h2"),
                line("First note,", *NOTES, "li", "#n1", "p"),
                line("its second paragraph.", *NOTES, "li", "#n1", "p"),
                line("Second note.", *NOTES, "li", "#n2", "p"),
                line("An aside note.", "aside", "#a1", "epub:footnote", "p"),
            ]
        )
    )
    assert kinds(doc) == [
        ("paragraph", "Cited.1"),
        ("paragraph", "More text."),
        ("heading", "Notes"),
        ("footnote", "First note,\nits second paragraph."),
        ("footnote", "Second note."),
        ("footnote", "An aside note."),
    ]
    assert {b.label for b in doc.blocks} == {""}  # no note prints its mark


def test_a_note_that_prints_its_mark_carries_it_as_label() -> None:
    doc = build_document(
        content(
            [
                runs(("Cited.", P), ("*", ("p", "sup", "epub:noteref", "link:p1-l2"))),
                line("* A starred note.", "aside", "epub:footnote", "p"),
            ]
        )
    )
    assert (doc.blocks[1].kind, doc.blocks[1].label) == (BlockKind.FOOTNOTE, "*")


# ---- tables, figures, captions (D-412, D-413) -----------------------------------------


def test_a_table_is_one_block_and_its_caption_a_caption_before_it() -> None:
    table = ("table",)
    doc = build_document(
        content(
            [
                line("Table 1: Results.", *table, "caption"),
                line("Group", *table, "thead", "tr", "th"),
                Img("a sparkline"),
                line("A", *table, "tbody", "tr", "td"),
                line("After.", "p"),
            ]
        )
    )
    assert kinds(doc) == [
        ("caption", "Table 1: Results."),
        ("table", "Group\nA"),
        ("paragraph", "After."),
    ]
    assert (doc.blocks[0].label, doc.blocks[0].describes) == ("Table 1", 1)
    assert [p.item for p in doc.blocks[1].parts] == ["p1-l2", "p1-i1", "p1-l3"]


def test_a_tables_caption_names_the_table_after_it_before_a_picture_before_it() -> None:
    doc = build_document(
        content([Img(), line("Table 2: Data.", "table", "caption"), line("a", "table", "td")])
    )
    assert [(b.kind.value, b.describes) for b in doc.blocks] == [
        ("figure", None),
        ("caption", 2),
        ("table", None),
    ]


def test_a_picture_inside_a_note_keeps_the_note_whole() -> None:
    note = (*NOTES, "li", "#n1")  # text right inside the note's element
    doc = build_document(content([line("See", *note), Img(), line("this.", *note, "br")]))
    assert kinds(doc) == [("footnote", "See\nthis.")]


def test_two_tables_with_nothing_between_them_are_one() -> None:
    """The tags carry no table identity (D-412)."""
    doc = build_document(content([line("a", "table", "td"), line("b", "table", "td")]))
    assert kinds(doc) == [("table", "a\nb")]


def test_each_picture_is_a_figure_and_a_figcaption_names_the_one_next_to_it() -> None:
    doc = build_document(
        content(
            [
                Img("a chart"),
                line("Figure 1: A chart.", "figure", "figcaption"),
                line("Text.", "p"),
                line("Figure 2. Caption first.", "figure", "figcaption"),
                Img(),
                Img(),
                line("Another caption.", "figure", "figcaption"),
            ]
        )
    )
    assert [(b.kind.value, b.label, b.describes) for b in doc.blocks] == [
        ("figure", "", None),
        ("caption", "Figure 1", 0),
        ("paragraph", "", None),
        ("caption", "Figure 2", 4),
        ("figure", "", None),
        ("figure", "", None),
        ("caption", "", 5),
    ]
    assert doc.blocks[0].text == ""


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Table 1", "Table 2"),
        ("Tabelle 1", "Tab. 2"),
        ("TABLE 1", "TAB. 2"),
        ("Table\u00a01", "Table\u00a02"),
    ],
)
def test_captions_above_neighbouring_tables_each_describe_the_table_under_them(
    first: str, second: str
) -> None:
    doc = build_document(
        content(
            [
                line(f"{first}: First.", "figure", "figcaption"),
                line("a", "figure", "table", "td"),
                line(f"{second}: Second.", "figure", "figcaption"),
                line("b", "figure", "table", "td"),
            ]
        )
    )
    assert [(b.kind.value, b.label, b.describes) for b in doc.blocks] == [
        ("caption", first, 1),
        ("table", "", None),
        ("caption", second, 3),
        ("table", "", None),
    ]


@pytest.mark.parametrize("listing", ["Listing 1", "Quelltext 1"])
def test_a_listing_caption_after_a_table_describes_its_code_block(listing: str) -> None:
    doc = build_document(
        content(
            [
                line("Table 1: Values.", "figure", "figcaption"),
                line("a", "figure", "table", "td"),
                line(f"{listing}: Helper.", "figure", "figcaption"),
                line("x = 1", "figure", "pre", "code"),
            ]
        )
    )
    assert [(b.kind.value, b.label, b.describes) for b in doc.blocks] == [
        ("caption", "Table 1", 1),
        ("table", "", None),
        ("caption", listing, 3),
        ("code", "", None),
    ]


@pytest.mark.parametrize(
    ("before", "label", "after"),
    [
        (Img(), "Table 1", line("a", "figure", "table", "td")),
        (Img(), "Tabelle 1", line("a", "figure", "table", "td")),
        (Img(), "Tab. 1", line("a", "figure", "table", "td")),
        (Img(), "Listing 1", line("x = 1", "figure", "pre", "code")),
        (Img(), "Quelltext 1", line("x = 1", "figure", "pre", "code")),
        (line("a", "table", "td"), "Figure 1", Img()),
        (line("a", "table", "td"), "Fig. 1", Img()),
        (line("a", "table", "td"), "Abbildung 1", Img()),
        (line("a", "table", "td"), "Abb. 1", Img()),
    ],
)
def test_a_caption_after_an_uncaptioned_item_of_another_kind_describes_its_own_kind(
    before: object, label: str, after: object
) -> None:
    doc = build_document(content([before, line(f"{label}: Named.", "figure", "figcaption"), after]))
    assert doc.blocks[1].label == label
    assert doc.blocks[1].describes == 2


@pytest.mark.parametrize(
    ("first", "second"),
    [("Figure 1", "Fig. 2"), ("Abbildung 1", "Abb. 2")],
)
def test_captions_under_neighbouring_pictures_each_describe_the_picture_above_them(
    first: str, second: str
) -> None:
    doc = build_document(
        content(
            [
                Img(),
                line(f"{first}: First.", "figure", "figcaption"),
                Img(),
                line(f"{second}: Second.", "figure", "figcaption"),
            ]
        )
    )
    assert [(b.kind.value, b.label, b.describes) for b in doc.blocks] == [
        ("figure", "", None),
        ("caption", first, 0),
        ("figure", "", None),
        ("caption", second, 2),
    ]


def test_two_captions_around_one_placeholder_both_describe_it() -> None:
    doc = build_document(
        content(
            [
                line("Figure 1: Above.", "figure", "figcaption"),
                Img(),
                line("Figure 2: Below.", "figure", "figcaption"),
            ]
        )
    )
    assert [(b.kind.value, b.label, b.describes) for b in doc.blocks] == [
        ("caption", "Figure 1", 1),
        ("figure", "", None),
        ("caption", "Figure 2", 1),
    ]


@pytest.mark.parametrize(
    ("text", "label"),
    [("Second table.", ""), ("Algorithm 1: Steps.", "Algorithm 1")],
)
def test_a_caption_without_a_fitting_kind_skips_an_already_captioned_table(
    text: str, label: str
) -> None:
    doc = build_document(
        content(
            [
                line("Table 1: First.", "figure", "figcaption"),
                line("a", "figure", "table", "td"),
                line(text, "figure", "figcaption"),
                line("b", "figure", "table", "td"),
            ]
        )
    )
    assert [(b.kind.value, b.label, b.describes) for b in doc.blocks] == [
        ("caption", "Table 1", 1),
        ("table", "", None),
        ("caption", label, 3),
        ("table", "", None),
    ]


def test_an_epub_with_two_tables_captioned_above_reads_each_skip_notice_in_place() -> None:
    epub = make_epub(
        "<figure><figcaption>Table 1: V</figcaption><table><tr><td>a</td></tr></table></figure>"
        "<figure><figcaption>Table 2: V</figcaption><table><tr><td>b</td></tr></table></figure>"
    )
    doc = build_document(read_epub(epub, "tables.epub"))
    run = run_steps(doc, StepContext("en"), BUILT_IN_STEPS, strict=True)
    assert not run.problems
    assert spoken_text(run.script()) == (
        "Table 1: V Table 1 is skipped. Table 2: V Table 2 is skipped."
    )


def test_svg_text_is_a_figure() -> None:
    doc = build_document(
        content([line("x axis", "svg", "text"), line("y axis", "svg", "text"), line("T.", "p")])
    )
    assert kinds(doc) == [("figure", "x axis\ny axis"), ("paragraph", "T.")]


def test_list_items_whose_numbering_is_not_text_carry_no_label() -> None:
    doc = build_document(
        content(
            [
                line("one", "ol", "li"),
                line("inner", "ol", "li", "ul", "li"),
                line("two", "ol", "li", "p"),
            ]
        )
    )
    assert [(b.kind, b.label) for b in doc.blocks] == [(BlockKind.LIST_ITEM, "")] * 3


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("- first point", "-"),
        ("* first point", "*"),
        ("\u2022 first point", "\u2022"),
        ("1. first point", "1."),
        ("12) first point", "12)"),
        ("100. first point", "100."),
        ("101) first point", "101)"),
        ("(a) first point", "(a)"),
        ("(iv) first point", "(iv)"),
        ("b) first point", "b)"),
    ],
)
def test_a_list_item_that_prints_its_marker_carries_it_as_label(text: str, label: str) -> None:
    # #571: one shape with PDF list items: the marker as printed is the label, and it stays
    # in the text, as core asks of every label
    doc = build_document(content([line(text, "ul", "li"), line("next", "ul", "li", "br")]))
    assert [(b.kind, b.text, b.label) for b in doc.blocks] == [
        (BlockKind.LIST_ITEM, f"{text}\nnext", label)
    ]


def test_a_plain_text_list_numbered_past_99_labels_every_item() -> None:
    """#917: plain text takes a number of up to three digits as a list marker (extraction's
    `_NUMBERED`), so the label reader does too: one shape for every item of the list."""
    doc = build_document(read_text(b"99. a\n100. b\n101. c\n\n100) d\n101) e\n", "n.txt"))
    assert [(b.kind.value, b.label, b.text) for b in doc.blocks] == [
        ("list_item", "99.", "99. a"),
        ("list_item", "100.", "100. b"),
        ("list_item", "101.", "101. c"),
        ("list_item", "100)", "100) d"),
        ("list_item", "101)", "101) e"),
    ]


@pytest.mark.parametrize(
    "text",
    ["1984 was a year", "1000. x", "-dash", "*emphasis*", "1.5 litres", "a)", "Ein Punkt", "(x"],
)
def test_a_list_item_that_opens_with_no_marker_carries_no_label(text: str) -> None:
    doc = build_document(content([line(text, "ol", "li")]))
    assert doc.blocks[0].label == ""


def test_only_list_items_take_a_marker_as_label() -> None:
    doc = build_document(content([line("- not an item", "p")]))
    assert [(b.kind, b.label) for b in doc.blocks] == [(BlockKind.PARAGRAPH, "")]


def test_a_plain_text_list_has_the_shape_of_a_pdf_list() -> None:
    """#571: plain-text list items carry their marker as label, as PDF list items do; the
    marker stays in the text, so the spoken text is unchanged."""
    text = "Our points:\n- first point\n- second point\n\n1. one\n2. two\n"
    doc = build_document(read_text(text.encode(), "notes.txt"))
    assert [(b.kind.value, b.label, b.text) for b in doc.blocks] == [
        ("paragraph", "", "Our points:"),
        ("list_item", "-", "- first point"),
        ("list_item", "-", "- second point"),
        ("list_item", "1.", "1. one"),
        ("list_item", "2.", "2. two"),
    ]


# ---- headings and sections (D-407, D-408) ---------------------------------------------


def test_levels_count_from_each_pages_highest_rank_closing_gaps() -> None:
    doc = build_document(
        content(
            [line("Title", "h1"), line("A", "h3"), line("B", "h3"), line("t", "p")],
            [line("1 Chapter", "h2"), line("1.1 Part", "h4"), line("t", "p")],
        )
    )
    assert tree(doc) == [
        ("Title", 1, 0),
        ("A", 2, 1),
        ("B", 2, 2),
        ("1 Chapter", 1, 4),
        ("1.1 Part", 2, 5),
    ]
    assert [doc.blocks[k].label for k in (4, 5)] == ["1", "1.1"]


def test_the_outline_gives_each_page_its_base_level() -> None:
    outline = (
        OutlineEntry("Part I", 1, 1),
        OutlineEntry("Chapter 1", 2, 2),
        OutlineEntry("Section", 2, 2, "p2-l3"),  # its own level, not its rank's
        OutlineEntry("Part II", 1, 4),
    )
    doc = build_document(
        content(
            [line("Part I", "h1")],
            [line("Chapter 1", "h2"), line("Lead", "h3"), line("Section", "h3"), line("t", "p")],
            [line("Continued", "h2")],  # no entry: the base of the page before
            [line("Part II", "h1")],
            outline=outline,
        )
    )
    assert tree(doc) == [
        ("Part I", 1, 0),
        ("Chapter 1", 2, 1),
        ("Lead", 3, 2),
        ("Section", 2, 3),
        ("Continued", 2, 5),
        ("Part II", 1, 6),
    ]


def test_a_single_top_entry_naming_the_book_is_skipped() -> None:
    outline = (OutlineEntry("Book", 1, 1), OutlineEntry("One", 2, 2), OutlineEntry("Two", 2, 3))
    doc = build_document(
        content([line("Book", "h1")], [line("One", "h2")], [line("Two", "h2")], outline=outline)
    )
    assert tree(doc) == [("Book", 1, 0), ("One", 1, 1), ("Two", 1, 2)]


def test_the_outline_makes_the_sections_of_pages_without_headings() -> None:
    outline = (
        OutlineEntry("Chapter One", 1, 1),
        OutlineEntry("2. The Second", 1, 2, "p2-l2"),
        OutlineEntry("Empty", 1, 3),
        OutlineEntry("Has headings", 1, 4),
    )
    doc = build_document(
        content(
            [line("CHAPTER ONE", "p", "span"), line("Text.", "p")],
            [line("Before.", "p"), line("The Second", "p"), line("Text.", "p")],
            [],
            [line("Own heading", "h2"), line("Text.", "p")],
            outline=outline,
        )
    )
    assert tree(doc) == [
        ("CHAPTER ONE", 1, 0),
        ("The Second", 1, 3),
        ("Own heading", 1, 5),
    ]
    assert [b.kind for b in doc.blocks[:5]] == [
        BlockKind.HEADING,
        BlockKind.PARAGRAPH,
        BlockKind.PARAGRAPH,
        BlockKind.HEADING,
        BlockKind.PARAGRAPH,
    ]


def test_an_entry_whose_title_is_not_printed_starts_a_section_without_a_heading() -> None:
    outline = (OutlineEntry("Titlepage", 1, 1), OutlineEntry("Story", 1, 2, "p2-l2"))
    doc = build_document(
        content(
            [line("By H. G. Wells.", "p")],
            [line("Epigraph.", "p"), line("It began.", "p")],
            outline=outline,
        )
    )
    assert tree(doc) == [("Titlepage", 1, 0), ("Story", 1, 2)]
    assert BlockKind.HEADING not in {b.kind for b in doc.blocks}


def test_letters_number_headings_only_where_several_do() -> None:
    lettered = build_document(content([line("A Proofs", "h2"), line("B More", "h2")]))
    assert [b.label for b in lettered.blocks] == ["A", "B"]
    single = build_document(content([line("A Note on Ethics", "h2")]))
    assert single.blocks[0].label == ""


def test_an_empty_heading_is_a_paragraph() -> None:
    doc = build_document(content([line(" ", "h2"), line("t", "p")]))
    assert doc.blocks[0].kind is BlockKind.PARAGRAPH
    assert doc.sections == ()


# ---- any tagged content ---------------------------------------------------------------

TAGS = [
    *("p", "h1", "h2", "h3", "h6", "li", "ol", "table", "td", "caption", "figure"),
    *("figcaption", "pre", "svg", "nav", "aside", "section", "em", "span", "math"),
    *("br", "hidden", "aria-hidden", "#n1", "#n2", "role:math", "role:doc-endnotes"),
    *("role:doc-endnote", "epub:footnote", "epub:toc", "epub:pagebreak", "role:doc-noteref"),
    *("link:p1-l1", "link:p1-l2", "link:p2-l1", "lang:en"),
]
texts = st.sampled_from(["x", " ", "1", "*", "Table 1: A", "Figure 2. B", "1.2 Head", "A B"])


@st.composite
def tagged_contents(draw: st.DrawFn) -> Content:
    pages = []
    for number in range(1, draw(st.integers(0, 3)) + 1):
        lines = []
        for k in range(draw(st.integers(0, 6))):
            pieces = draw(
                st.lists(
                    st.tuples(texts, st.lists(st.sampled_from(TAGS), max_size=5).map(tuple)),
                    min_size=1,
                    max_size=3,
                )
            )
            lines.append(TextLine(f"p{number}-l{k + 1}", runs(*pieces)))
        pictures = [
            Picture(f"p{number}-i{k + 1}", alt=draw(texts)) for k in range(draw(st.integers(0, 2)))
        ]
        ids = [item.id for item in (*lines, *pictures)]
        order = tuple(draw(st.permutations(ids))) if draw(st.booleans()) else ()
        pages.append(Page(number, tuple(lines), tuple(pictures), order=order))
    built = tuple(pages)
    return Content(
        Source("x.epub", SourceFormat.EPUB),
        built,
        Metadata(title=draw(texts)),
        outline=draw(outlines(built)),
    )


@given(tagged_contents())
def test_any_tagged_content_gives_a_document_keeping_every_item_once(found: Content) -> None:
    """Never fails; every item is in exactly one block (the `Document` checks it); a heading
    comes from an h tag or an outline entry; sections start in reading order."""
    doc = build_document(found)
    items = found.items()
    named = {entry.item for entry in found.outline if entry.item}
    pages = {entry.page for entry in found.outline}
    for block in doc.blocks:
        if block.kind is BlockKind.HEADING:
            first = items[block.parts[0].item]
            tags = {t for run in getattr(first[1], "runs", ()) for t in run.tags}
            assert (
                tags & {"h1", "h2", "h3", "h6"}
                or {p.item for p in block.parts} & named
                or first[0].number in pages
            )
    starts = [s.start for s in _flat(doc.sections)]
    assert starts == sorted(set(starts))


def _flat(sections: tuple) -> list:
    return [x for s in sections for x in (s, *_flat(s.children))]


# ---- #192 -------------------------------------------------------


def _note_label(text: str) -> str:
    doc = build_document(
        content(
            [
                runs(("Cited.", P), ("1", ("p", "a", "epub:noteref", "link:p1-l2"))),
                line(text, "aside", "epub:footnote", "p"),
            ]
        )
    )
    return doc.blocks[1].label


def test_a_note_takes_its_mark_as_label_only_as_a_word_of_its_own() -> None:
    """M1: "1984 was a novel." is not note 1 printed "1" and then "984 was a novel."."""
    assert _note_label("1984 was a novel.") == ""
    assert _note_label("1a is a variant.") == ""
    assert _note_label("1.5 litres.") == ""
    assert _note_label("1. Text.") == "1"
    assert _note_label("1) Text.") == "1"
    assert _note_label("1 Text.") == "1"


def test_a_formula_number_has_the_shape_pdf_formulas_have() -> None:
    """M2: a function's bracketed argument at the end is no formula number."""
    texts = [
        "f(x) = \\sin(x)",
        "\\psi(t)",
        "g(n)",
        "a = b (2)",
        "c = d (A.2)",
        "e = f \\tag{3}",
        "x (16a)",
    ]
    doc = build_document(content([line(text, "div", "role:math") for text in texts]))
    assert [b.label for b in doc.blocks] == ["", "", "", "2", "A.2", "3", "16a"]


def test_the_captions_of_two_neighbouring_figures_stay_apart() -> None:
    """M3: a figcaption that opens with its own label starts the next figure's caption."""
    doc = build_document(
        content(
            [
                Img(),
                line("Figure 2: bee", "figure", "figcaption"),
                line("Figure 3: cee above", "figure", "figcaption"),
                Img(),
                line("one caption", "figure", "figcaption", "p"),
                line("in two paragraphs", "figure", "figcaption", "p"),
            ]
        )
    )
    assert [(b.kind.value, b.text, b.label, b.describes) for b in doc.blocks] == [
        ("figure", "", "", None),
        ("caption", "Figure 2: bee", "Figure 2", 0),
        ("caption", "Figure 3: cee above", "Figure 3", 3),
        ("figure", "", "", None),
        ("caption", "one caption\nin two paragraphs", "", 3),
    ]


def test_a_heading_of_inline_maths_stays_a_heading() -> None:
    """S1: maths inside an h1 does not make it a formula; its section stays."""
    doc = build_document(content([line("E=mc^2", "h1", "span", "role:math"), line("t", "p")]))
    assert doc.blocks[0].kind is BlockKind.HEADING
    assert tree(doc) == [("E=mc^2", 1, 0)]


def test_the_first_outline_entry_for_a_page_sets_its_base_level() -> None:
    """S2 (a): two entries for one page; the first one's level counts (D-407)."""
    outline = (
        OutlineEntry("Part", 1, 1),
        OutlineEntry("Chapter", 1, 2),
        OutlineEntry("Inside", 2, 2, "p2-l2"),
    )
    doc = build_document(
        content(
            [line("Part", "h1")],
            [line("Chapter", "h2"), line("Text.", "p")],
            outline=outline,
        )
    )
    assert tree(doc) == [("Part", 1, 0), ("Chapter", 1, 1)]


def test_the_first_of_two_entries_naming_one_block_starts_its_section() -> None:
    """S2 (b): on a page without headings, a later entry for the same block is ignored."""
    outline = (OutlineEntry("One", 1, 1), OutlineEntry("Two", 2, 1), OutlineEntry("Three", 1, 2))
    doc = build_document(content([line("Text.", "p")], [line("More.", "p")], outline=outline))
    assert tree(doc) == [("One", 1, 0), ("Three", 1, 1)]


def test_a_section_title_leaves_out_a_noteref_mark() -> None:
    """S3: the chapter name is "Intro", the heading's text stays as printed."""
    doc = build_document(
        content(
            [
                runs(("Intro", ("h2",)), ("1", ("h2", "a", "epub:noteref", "link:p1-l2"))),
                line("A note.", "aside", "epub:footnote", "p"),
                runs(("2", ("h2", "sup", "a", "role:doc-noteref", "link:p1-l2"))),
            ]
        )
    )
    assert doc.blocks[0].text == "Intro1"
    assert tree(doc) == [("Intro", 1, 0), ("2", 1, 2)]  # a mark alone keeps its text


def test_a_hidden_line_after_a_br_is_furniture_of_its_own() -> None:
    """S4: `<p>a<br/><span hidden>secret</span><br/>b</p>`: the hidden line is not read."""
    doc = build_document(
        content(
            [
                line("shown", "p"),
                line("secret", "p", "span", "hidden", "br"),
                line("shown again", "p", "br"),
            ]
        )
    )
    assert [(b.kind.value, b.text) for b in doc.blocks] == [
        ("paragraph", "shown"),
        ("furniture", "secret"),
        ("paragraph", "shown again"),
    ]


def test_any_nav_is_furniture() -> None:
    """N3: landmarks and a page list in the spine are navigation, not text."""
    doc = build_document(
        content(
            [
                line("Cover", "nav", "epub:landmarks", "ol", "li", "a", "link:p1"),
                line("1", "nav", "epub:page-list", "ol", "li", "a", "link:p1"),
            ]
        )
    )
    assert [(b.kind, b.role) for b in doc.blocks] == [(BlockKind.FURNITURE, FurnitureRole.CONTENTS)]
