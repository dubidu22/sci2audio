"""Contents pages with their page numbers at the left edge (#529), contents that run on to
the next page (#1942), page labels printed in a running head (#535) and page labels the
file's page-label table states (#41), on made-up pages (600 x 800 points, body text in 10
point)."""

from dataclasses import replace

from test_layout import (
    LEFT,
    RIGHT,
    column,
    content,
    head_roles,
    journal,
    journal_page,
    line,
    page_with_head,
    roles,
    short,
    texts,
)

from sci2audio.core import (
    BlockKind,
    Box,
    Content,
    Document,
    Drawing,
    Page,
    Source,
    SourceFormat,
    TextLine,
)
from sci2audio.layout import build_document

# ---- a table of contents with its page numbers at the left edge (#529) -----------------

NUMBERS = LEFT  # the column of page numbers
INDENT = LEFT + 34  # where each entry's text starts, as on the German journal's page


def entry(page: str, rows: list[str], top: float) -> list[TextLine]:
    """An entry: its page number at the left edge, its first row beside it, and the rest of
    its rows at the entry's indent, 11 points apart."""
    first = [line(page, NUMBERS, top, NUMBERS + 5 * len(page)), line(rows[0], INDENT, top, 330)]
    return first + [line(text, INDENT, top + 11 * k, 330) for k, text in enumerate(rows[1:], 1)]


def contents_page(
    title: str, entries: list[tuple[str, list[str]]], after: list[TextLine]
) -> list[TextLine]:
    """A title, the entries 22 points apart from y 130, then `after` (from y 500)."""
    lines, top = [line(title, LEFT, 100, 140, size=14)], 130.0
    for page, rows in entries:
        lines += entry(page, rows, top)
        top += 11 * len(rows) + 11
    return [*lines, *after]


ENTRIES = [
    ("4", ["IN MEMORIAM", "A. Writer, a made-up name for the tests"]),
    (
        "6",
        [
            "ON THE OCCASION",
            "B. Writer/C. Writer",
            "On the history of a made-up theory.",
            "A symposium we wrote for these tests,",
            "in four rows after the first one",
        ],
    ),
    ("17", ["D. Writer", "One more title of our own"]),
    ("30", ["E. Writer", "And the last of them"]),
]


def test_a_contents_page_with_its_page_numbers_at_the_left_edge_is_furniture() -> None:
    """#529: title, every number and every row of each entry, up to four rows after its
    first; the body text after it stays text."""
    for title in ("Contents", "Inhalt", "Inhaltsverzeichnis"):
        after = column("text-", LEFT, RIGHT, 500, 6)
        doc = build_document(content(contents_page(title, ENTRIES, after)))
        rows = sum(len(rows) + 1 for _, rows in ENTRIES)  # each entry's number is a line too
        assert roles(doc) == ["contents"] * (1 + rows), title
        assert texts(doc, BlockKind.PARAGRAPH) == [li.text for li in after]


def test_a_fifth_row_after_an_entry_s_first_ends_the_contents() -> None:
    """An entry runs on for at most `contents_rows` rows: a fifth is not taken, and so
    nothing after it is."""
    rows = ["F. Writer", "row 1", "row 2", "row 3", "row 4", "row 5 is too many"]
    doc = build_document(content(contents_page("Contents", [("3", rows), ("9", ["G"])], [])))
    furniture = texts(doc, BlockKind.FURNITURE)
    assert furniture == ["Contents", "3", *rows[:5]]
    assert "row 5 is too many" in texts(doc, BlockKind.PARAGRAPH)


def test_numbered_rows_without_a_contents_title_stay_text() -> None:
    """A numbered list set like the entries ("1" at the left edge, its text at an indent),
    with no contents title above it, is text."""
    lines = contents_page("Results", [("1", ["First point"]), ("2", ["Second point"])], [])
    doc = build_document(content([*lines, *column("text-", LEFT, RIGHT, 500, 6)]))
    assert roles(doc) == []
    read = "\n".join(texts(doc))
    assert "First point" in read
    assert "Second point" in read


def test_a_numbered_heading_after_the_contents_is_not_an_entry() -> None:
    """Page numbers never go down from entry to entry: "1 Introduction" after the entry for
    page 30, set like an entry, is the text's first heading."""
    heading = [line("1", NUMBERS, 400, NUMBERS + 5), line("Introduction", INDENT, 400, 200)]
    body = column("text-", LEFT, RIGHT, 430, 6)
    doc = build_document(content(contents_page("Inhalt", ENTRIES, [*heading, *body])))
    assert "Introduction" not in texts(doc, BlockKind.FURNITURE)
    assert "Introduction" in "\n".join(texts(doc))
    assert texts(doc, BlockKind.FURNITURE)[-1] == "And the last of them"


def test_a_row_at_the_left_edge_without_a_number_ends_the_contents() -> None:
    """A row that is neither an entry nor at the entries' indent (a body line at the left
    edge, or a section line without a page number) ends the contents; so does a body line
    within reach of a narrow indent but not right of the page numbers."""
    body = column("text-", LEFT, RIGHT, 300, 6)
    doc = build_document(content(contents_page("Contents", ENTRIES[:1], body)))
    assert texts(doc, BlockKind.FURNITURE) == ["Contents", "4", *ENTRIES[0][1]]
    assert texts(doc, BlockKind.PARAGRAPH) == [li.text for li in body]
    narrow = [  # the entry's text 12 points right of its number: less than `contents_reach`
        line("Contents", LEFT, 100, 140, size=14),
        line("4", LEFT, 130, LEFT + 5),
        line("A. Writer", LEFT + 12, 130, 300),
        *body,
    ]
    doc = build_document(content(narrow))
    assert texts(doc, BlockKind.FURNITURE) == ["Contents", "4", "A. Writer"]


def test_numbers_away_from_the_left_edge_or_the_entries_indent_are_no_entries() -> None:
    """After the title, a number in the middle of the page with text beside it is no entry;
    after an entry, a number at the left edge whose text stands far from the entries'
    indent (a table row) ends the contents."""
    middle = [line("12", 300, 130, 310), line("A. Writer", 334, 130, 500)]
    body = column("text-", LEFT, RIGHT, 300, 6)
    doc = build_document(content([line("Contents", LEFT, 100, 140, size=14), *middle, *body]))
    assert roles(doc) == []
    table = [line("9", NUMBERS, 170, NUMBERS + 5), line("0.93", 400, 170, 430)]
    lines = contents_page("Contents", ENTRIES[:1], [*table, *body])
    doc = build_document(content(lines))
    assert texts(doc, BlockKind.FURNITURE) == ["Contents", "4", *ENTRIES[0][1]]


def test_two_entries_on_one_page_are_both_entries() -> None:
    """Page numbers may repeat (two short pieces on one page): they never go down, but they
    may stay (#558)."""
    entries = [("4", ["A. Writer", "A short piece"]), ("4", ["B. Writer", "Another one"])]
    entries += [("9", ["C. Writer", "The next piece"])]
    doc = build_document(content(contents_page("Contents", entries, [])))
    rows = sum(len(rows) + 1 for _, rows in entries)
    assert roles(doc) == ["contents"] * (1 + rows)


def test_a_lone_number_after_the_title_is_no_entry() -> None:
    """A row holding only a number has no entry text beside it: it and what follows stay
    text (#558)."""
    lone = line("3", NUMBERS, 130, NUMBERS + 5)
    rows = [line("A. Writer", INDENT, 141, 330), line("A title of our own", INDENT, 152, 330)]
    body = column("text-", LEFT, RIGHT, 300, 6)
    doc = build_document(content([line("Contents", LEFT, 100, 140, size=14), lone, *rows, *body]))
    assert roles(doc) == []


def test_jittered_numbers_and_indents_as_printed_are_still_entries() -> None:
    """The German page as measured: page numbers right-aligned ("9" starts 5 points right of
    "17"), entry texts starting between 87.4 and 89.1, a run-on row at 89.1 (#558,
    S1c). Every row is contents."""
    x = LEFT - 53.9  # the page's numbers start at 53.9 there, here at LEFT
    printed = [  # (page, its x, the entry's rows with their x)
        ("4", 58.9, [("IN MEMORIAM", 87.9), ("A. Writer, a name", 87.9)]),
        ("9", 58.9, [("B. Writer", 87.7), ("A first title", 87.9), ("run on", 89.1)]),
        ("17", 53.9, [("C. Writer", 87.4), ("A second title", 87.9)]),
        ("30", 53.9, [("D. Writer", 87.9), ("A third title", 88.6)]),
    ]
    lines, top = [line("Contents", LEFT, 100, 140, size=14)], 130.0
    for page, at, rows in printed:
        lines.append(line(page, at + x, top, at + x + 5 * len(page)))
        lines += [line(text, left + x, top + 11 * k, 330) for k, (text, left) in enumerate(rows)]
        top += 11 * len(rows) + 11
    body = column("text-", LEFT, RIGHT, 400, 6)
    doc = build_document(content([*lines, *body]))
    assert roles(doc) == ["contents"] * len(lines)
    assert texts(doc, BlockKind.PARAGRAPH) == [li.text for li in body]


def test_entries_whose_indent_drifts_away_from_the_first_end_the_contents() -> None:
    """Each entry's text is compared with the first entry's indent, not the one before: an
    indent creeping 8 points per entry ends the contents at the entry that stands more than
    `contents_reach` (20 points here) from the first (#558)."""
    lines, top = [line("Contents", LEFT, 100, 140, size=14)], 130.0
    for k, page in enumerate(["3", "5", "7", "9"]):
        lines += [
            line(page, NUMBERS, top, NUMBERS + 5),
            line(f"Writer {k}", INDENT + 8 * k, top, 330),
        ]
        top += 22
    body = column("text-", LEFT, RIGHT, 300, 6)
    doc = build_document(content([*lines, *body]))
    assert texts(doc, BlockKind.FURNITURE) == [
        "Contents",
        "3",
        "Writer 0",
        "5",
        "Writer 1",
        "7",
        "Writer 2",
    ]


# ---- a table of contents that runs on to the next page (#1942) ------------------------


def leader_rows(first: int, count: int, top: float) -> list[TextLine]:
    """Contents rows 14 points apart, as LaTeX sets them: the entry's number, its title with
    dot leaders, and its page number at the right edge."""
    lines = []
    for k in range(first, first + count):
        y = top + 14 * (k - first)
        lines += [
            line(f"{k}.1", LEFT + 16, y, LEFT + 30),
            line(f"Section {k}" + " ." * 30, LEFT + 40, y, 492),
            line(str(k), 510, y, RIGHT),
        ]
    return lines


TITLE = line("A report of our own", LEFT, 30, 400, size=20)  # in the top band: not furniture
HEADING = [line("1", LEFT, 200, LEFT + 7, size=12), line("Introduction", LEFT + 20, 200, 160)]


def read(doc: Document) -> list[str]:
    """The printed lines of every block but furniture, in reading order."""
    return [
        text for b in doc.blocks if b.kind is not BlockKind.FURNITURE for text in b.text.split("\n")
    ]


def test_a_table_of_contents_runs_on_to_the_top_of_the_next_pages() -> None:
    """#1942: a table of contents that fills its page to the foot goes on at the top of the
    next page, and of the page after when it fills that one too: those rows (entry numbers,
    titles with dot leaders, page numbers) are contents like the first page's. The run-on
    ends at the first row that is no entry: the first heading and the text are read."""
    first = [TITLE, line("Contents", LEFT, 100, 140, size=14), *leader_rows(1, 40, 130)]
    full, rest = leader_rows(41, 43, 100), leader_rows(84, 5, 100)
    body = column("text-", LEFT, RIGHT, 230, 20)
    doc = build_document(content(first, full, [*rest, *HEADING, *body]))
    assert roles(doc) == ["contents"] * (len(first) - 1 + len(full) + len(rest))
    assert read(doc) == [TITLE.text, "1 Introduction", *(li.text for li in body)]


def test_a_footnote_under_the_contents_does_not_end_them_at_the_page_s_foot() -> None:
    """The regMMD paper prints its corresponding author's note under the contents' last
    row on page 1: notes stand at the foot of any page, so the contents still run on."""
    first = [TITLE, line("Contents", LEFT, 100, 140, size=14), *leader_rows(1, 40, 130)]
    note = line("*Corresponding author: a.writer@example.org", LEFT, 704, 260, size=8)
    rule = Drawing("rule", Box(LEFT, 700, LEFT + 150, 700.4))
    rest = leader_rows(41, 3, 100)
    body = column("text-", LEFT, RIGHT, 230, 20)
    doc = build_document(content([*first, note], [*rest, *HEADING, *body], drawings=(rule,)))
    contents = [b.text for b in doc.blocks if b.role and b.role.value == "contents"]
    assert contents == [li.text for li in [*first[1:], *rest]]
    assert read(doc) == [TITLE.text, note.text, "1 Introduction", *(li.text for li in body)]


def test_contents_that_end_before_the_page_s_foot_do_not_run_on() -> None:
    """Text after the last entry ends the contents on their page: rows ending in a number at
    the right edge at the top of the next page (a table, a list of figures with no title of
    its own) stay text."""
    after = column("text-", LEFT, RIGHT, 300, 20)
    first = [TITLE, line("Contents", LEFT, 100, 140, size=14), *leader_rows(1, 5, 130), *after]
    rows = leader_rows(6, 3, 100)
    doc = build_document(content(first, [*rows, *column("more-", LEFT, RIGHT, 230, 20)]))
    assert roles(doc) == ["contents"] * 16
    assert not {li.text for li in rows} & set(texts(doc, BlockKind.FURNITURE))


def entries_from(top: float, entries: list[tuple[str, list[str]]]) -> list[TextLine]:
    """Left-edge entries from `top`, 11 points between rows and between entries."""
    lines = []
    for page, rows in entries:
        lines += entry(page, rows, top)
        top += 11 * len(rows) + 11
    return lines


MORE = [("34", ["F. Writer", "A piece on the next page"]), ("41", ["G. Writer", "The last"])]


def test_a_left_edge_table_of_contents_runs_on_to_the_top_of_the_next_pages() -> None:
    """#2031: contents with their page numbers at the left edge that fill their page to the
    foot go on at the top of the next page, and of the page after when they fill that one
    too, under the rule of #1942; the text after the last entry is read."""
    first = contents_page("INHALT", ENTRIES, [])
    full = entries_from(100, MORE)
    rest = entries_from(100, [("52", ["H. Writer", "One more piece"])])
    body = column("text-", LEFT, RIGHT, 230, 20)
    doc = build_document(content(first, full, [*rest, *body]))
    assert roles(doc) == ["contents"] * (len(first) + len(full) + len(rest))
    assert read(doc) == [li.text for li in body]


def test_a_numbered_heading_at_the_next_page_s_top_does_not_run_on() -> None:
    """Page numbers never go down across the page break: "1 Einleitung", set like an entry
    at the top of the page after contents ending in page 30, is the text's first heading."""
    first = contents_page("INHALT", ENTRIES, [])
    heading = entries_from(100, [("1", ["Einleitung"])])
    body = column("text-", LEFT, RIGHT, 130, 20)
    doc = build_document(content(first, [*heading, *body]))
    assert roles(doc) == ["contents"] * len(first)
    assert read(doc) == ["1 Einleitung", *(li.text for li in body)]


def test_a_left_edge_table_of_contents_with_text_under_it_does_not_run_on() -> None:
    """Text under the last entry ends the contents on their page: entry-shaped rows at the
    top of the next page stay text."""
    after = column("text-", LEFT, RIGHT, 500, 6)
    first = contents_page("INHALT", ENTRIES, after)
    rows = entries_from(100, MORE)
    doc = build_document(content(first, [*rows, *column("more-", LEFT, RIGHT, 230, 20)]))
    assert roles(doc) == ["contents"] * (len(first) - len(after))
    assert not {li.text for li in rows} & set(texts(doc, BlockKind.FURNITURE))


def test_a_run_on_keeps_the_kind_of_contents_that_ran_on() -> None:
    """Contents with their page numbers at the right edge run on as rows of that kind only,
    and left-edge contents as left-edge entries only: rows of the other kind at the next
    page's top stay text."""
    left = contents_page("INHALT", ENTRIES, [])
    leaders = leader_rows(41, 3, 100)
    body = column("text-", LEFT, RIGHT, 230, 20)
    doc = build_document(content(left, [*leaders, *body]))
    assert roles(doc) == ["contents"] * len(left)
    right = [TITLE, line("Contents", LEFT, 100, 140, size=14), *leader_rows(1, 40, 130)]
    rows = entries_from(100, MORE)
    doc = build_document(content(right, [*rows, *body]))
    assert roles(doc) == ["contents"] * (len(right) - 1)


# ---- a page number printed in the running head line (#535) ----------------------------


def test_a_page_number_inside_the_running_head_is_the_page_s_label() -> None:
    """#535: "Tests in Print ∙ 61" on odd pages and "62 ∙ Journal of Tests ∙ 55/17" on even
    ones: the number that goes up with the page (page + 54) is the label; "55/17" is not."""
    doc = build_document(journal(6))
    assert doc.page_labels == ("55", "56", "57", "58", "59", "60")


def test_a_smaller_running_head_gives_its_page_number_too() -> None:
    """A head set smaller than the body, found by its shape (D-326), with the page number
    at its start or end: the label as well."""
    pages = [
        page_with_head(n, f"{n + 10} Journal of Tests" if n % 2 else f"In Print {n + 10}", 40, 8)
        for n in range(1, 5)
    ]
    doc = build_document(content(*pages))
    assert head_roles(doc) == [pages[n][0].text for n in range(4)]
    assert doc.page_labels == ("11", "12", "13", "14")


def test_a_number_in_a_head_that_does_not_follow_the_pages_is_no_label() -> None:
    """The same number on every page ("Heft 55") is a running head but no page label; nor
    is a number that fits one page only."""
    pages = [page_with_head(n, "Journal of Tests ∙ Heft 3", 40, 8) for n in range(1, 6)]
    doc = build_document(content(*pages))
    assert len(head_roles(doc)) == 5
    assert doc.page_labels == ("",) * 5


def test_a_page_number_of_its_own_comes_before_the_one_in_the_head() -> None:
    """A page that prints a page number alone at its foot keeps that label (#31)."""
    pages = []
    for n in range(1, 4):
        lines, drawings = journal_page(n)
        body = lines[:-6]
        body[-1] = short(body[-1])
        pages.append(
            Page(
                n,
                (*body, line(str(n + 100), 300, 770, 316)),
                drawings=tuple(drawings),
                width=600,
                height=800,
            )
        )
    doc = build_document(Content(Source("test.pdf", SourceFormat.PDF), tuple(pages)))
    assert doc.page_labels == ("101", "102", "103")


# ---- the page labels the file states in its page-label table (#41) --------------------


def stated(doc_content: Content, *labels: str) -> Content:
    """The content with each page's label as its file's page-label table states it."""
    pages = tuple(
        replace(p, stated_label=s) for p, s in zip(doc_content.pages, labels, strict=True)
    )
    return replace(doc_content, pages=pages)


def numbered_pages(printed: list[str]) -> Content:
    """A page of text per entry, with the entry printed alone at its foot as its page
    number ("" prints none)."""
    pages = []
    for n, number in enumerate(printed, start=1):
        body = column(f"p{n}-", LEFT, RIGHT, 100, 40)
        body[-1] = short(body[-1])
        foot = [line(number, 300, 770, 300 + 6 * len(number))] if number else []
        pages.append([*body, *foot])
    return content(*pages)


def test_a_page_that_prints_no_number_takes_the_label_the_file_states() -> None:
    printed = numbered_pages(["", "2", "3"])
    assert build_document(printed).page_labels == ("", "2", "3")
    doc = build_document(stated(printed, "1", "2", "3"))
    assert doc.page_labels == ("1", "2", "3")


def test_the_printed_number_wins_over_a_different_stated_label() -> None:
    """The table says "iv" and "v", the pages print 2 and 3: the printed numbers stay (#41),
    the stated label fills only the page that prints none."""
    doc = build_document(stated(numbered_pages(["", "2", "3"]), "iii", "iv", "v"))
    assert doc.page_labels == ("iii", "2", "3")


def test_a_number_in_the_running_head_wins_over_the_stated_label() -> None:
    doc = build_document(stated(journal(4), "a", "b", "c", "d"))
    assert doc.page_labels == ("55", "56", "57", "58")


def test_a_stated_label_is_taken_without_its_outer_white_space() -> None:
    """A blank stated label is none; the table's own prefix inside a label stays."""
    doc = build_document(stated(numbered_pages(["", "", ""]), " A-1 ", "  ", ""))
    assert doc.page_labels == ("A-1", "", "")
