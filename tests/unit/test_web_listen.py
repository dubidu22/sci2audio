"""The Listen page of the Working Reader (#392, #393; D-665 conflicts 2 and 3, D-704b): the
audiobook's own edits drawn on the text, the guard that draws them only for an audiobook of
this version of sci2audio, the Changes and Chapters panel, the dock's ticks and clock, and
the sentence announcements the person can switch on.

Part one builds views from hand-made documents and steps; part two reads the page after a
real audio job with the fake voice (as `test_web_player` does).
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from audiobook_builder import TITLES, Bench, command_line
from epub_maker import make_epub
from long_book import CHAPTERS, PAGES, PARAGRAPHS, long_book
from test_web_player import _Mover, make, player_data, readalong, record, server, work_of
from web_helpers import (
    events,
    offline,  # noqa: F401 - fixture
    voices_installed,  # noqa: F401 - fixture
)

from sci2audio import __version__
from sci2audio.core import Block, BlockKind, Document, Edit, EditKind, Section, Span
from sci2audio.testing.documents import make_document
from sci2audio.textprep import (
    BUILT_IN_STEPS,
    DEFAULT_SWITCHED_OFF,
    Category,
    PluginInfo,
    Stage,
    Status,
    StepContext,
    TextStep,
)
from sci2audio.web import player
from sci2audio.web.i18n import strings
from sci2audio.web.pages import templates
from sci2audio.web.player import (
    ChangeView,
    Part,
    PlayerView,
    StepRuns,
    _shown,
    build_view,
    shown,
)

THIS = __version__


class _Edits(TextStep):
    """Proposes the given edits, in the given category, in every block holding TEXT."""

    languages = ("*",)
    stage = Stage.INLINE

    def __init__(self, category: Category, *edits: tuple[int, int, EditKind, str]) -> None:
        self.id = f"test-{category}"
        self.category = category
        self.edits = edits

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return [
            Edit(Span(block, start, end), kind, "a test edit", self.id, replacement=said)
            for block, found in enumerate(document.blocks)
            if found.text == TEXT
            for start, end, kind, said in self.edits
        ]


def steps_with(*extra: TextStep) -> list[TextStep]:
    """The built-in steps with `extra` in their place: block steps first, moves last."""
    return [
        step
        for stage in (Stage.BLOCK, Stage.INLINE, Stage.MOVE)
        for step in (*BUILT_IN_STEPS, *extra)
        if step.stage is stage
    ]


TEXT = "It fell by 12 ms (Okafor, 2021) on early shifts. Naps were not counted."
CITATION = (TEXT.index(" (Okafor"), TEXT.index(" on early"))
UNIT = (TEXT.index("ms"), TEXT.index("ms") + 2)
FIRST = (0, TEXT.index("Naps") - 1)
SECOND = (TEXT.index("Naps"), len(TEXT))


def paper() -> Document:
    return make_document([("heading", "1 Results"), ("paragraph", TEXT)])


def listen(
    *steps: TextStep, made_with: str = THIS, switched_off: frozenset[str] = frozenset()
) -> PlayerView:
    data = readalong([(0, 0, 9), (1, *FIRST), (1, *SECOND)])
    return build_view(
        paper(),
        record(chunks=3, made_with=made_with, switched_off=switched_off),
        data,
        steps_with(*steps),
    )


def citation_and_unit() -> list[TextStep]:
    return [
        _Edits(Category.CITATIONS, (*CITATION, EditKind.REMOVE, "")),
        # the built-in unit step reads "ms" the same way, in the same category
        _Edits(Category.NUMBERS_AND_UNITS, (*UNIT, EditKind.REPLACE, "milliseconds")),
    ]


def sentence(view: PlayerView, element: str) -> Any:
    for chapter in view.chapters:
        for block in chapter.blocks:
            for piece in block.pieces:
                if piece.element == element:
                    return piece
    raise AssertionError(element)


# ---- the marks (#392, D-665 conflict 2) ------------------------------------------------


def test_a_cut_and_a_reading_show_inside_their_sentence_which_keeps_its_span() -> None:
    view = listen(*citation_and_unit())
    assert view.marked
    first = sentence(view, "s1")
    assert first.text == shown(TEXT, *FIRST)  # the element still holds exactly its span
    assert "".join(part.text for part in first.parts) == first.text
    assert first.parts == (
        Part("It fell by 12 "),
        Part("ms", "said", "milliseconds"),
        Part(" (Okafor, 2021)", "cut"),
        Part(" on early shifts."),
    )
    assert sentence(view, "s2").parts == ()  # nothing changed in it: plain text


def test_a_mark_across_the_cut_of_a_cut_sentence_is_drawn_in_the_joined_sentence() -> None:
    """#480 (plans/480-c2-tests.md item 5): the voice's cut falls inside the citation, so the
    cut mark lies across the join; the joined sentence draws it whole, and its parts still
    join up to the sentence's text."""
    middle = TEXT.index("2021")
    data = readalong([(0, 0, 9), (1, 0, middle), (1, middle, FIRST[1]), (1, *SECOND)], joins=(2,))
    view = build_view(
        paper(), record(chunks=4, made_with=THIS), data, steps_with(*citation_and_unit())
    )
    assert [c[3] for c in view.chunks] == ["s0", "s1", "s1", "s3"]
    first = sentence(view, "s1")
    assert first.text == shown(TEXT, *FIRST)
    assert "".join(part.text for part in first.parts) == first.text
    assert first.parts == (
        Part("It fell by 12 "),
        Part("ms", "said", "milliseconds"),
        Part(" (Okafor, 2021)", "cut"),
        Part(" on early shifts."),
    )


def test_a_category_switched_off_for_the_audiobook_is_not_marked() -> None:
    # the job's own settings (audio.json) decide, never today's switches (D-665)
    view = listen(*citation_and_unit(), switched_off=frozenset({"citations"}))
    assert sentence(view, "s1").parts == (
        Part("It fell by 12 "),
        Part("ms", "said", "milliseconds"),
        Part(" (Okafor, 2021) on early shifts."),
    )


def test_an_audiobook_of_another_version_shows_no_marks() -> None:
    """D-704b: the steps that rebuild the run are the audiobook's only when the same version
    of sci2audio made it; a wrong mark is worse than none."""
    for other in ("0.9.0", ""):
        view = listen(*citation_and_unit(), made_with=other)
        assert not view.marked
        assert view.made_with == other
        assert all(piece.parts == () for piece in view.chapters[0].blocks[0].pieces)
        assert {change.count for change in view.changes} == {None}


def test_a_reading_that_looks_like_the_print_and_a_whole_block_are_not_marked() -> None:
    ligature = "ﬁ"  # the Unicode step reads it as "fi": it looks the same
    text = f"A {ligature}ne result. The end."
    document = make_document([("heading", "1 One"), ("paragraph", text), ("paragraph", "Gone.")])
    same = _Edits(Category.CHARACTERS, (2, 3, EditKind.REPLACE, "fi"))

    class _Whole(TextStep):
        id = "whole"
        languages = ("*",)
        category = Category.REFERENCES
        stage = Stage.BLOCK

        def find(self, document: Document, context: StepContext) -> list[Edit]:
            return [Edit(Span(2, 0, 5), EditKind.REMOVE, "a whole block", self.id)]

    data = readalong([(0, 0, 5), (1, 0, 13), (1, 14, len(text))])
    view = build_view(
        document,
        record(chunks=3, made_with=THIS),
        data,
        steps_with(same, _Whole()),
    )
    blocks = view.chapters[0].blocks
    assert all(piece.parts == () for block in blocks for piece in block.pieces)
    assert not blocks[1].read  # the whole block says "Not read" instead
    # the panel counts what the page shows: the cut block, not the look-alike (#462)
    counts = {c.category: c.count for c in view.changes}
    assert counts["characters"] == 0
    assert counts["references"] == 1


def test_a_joined_word_and_a_placeholders_notice_are_not_marked() -> None:
    """The hyphen step's join shows as the joined word (#286); a placeholder's notice box
    already says what was read in its place."""
    text = "A re-\nsult was seen. The end."
    blocks = [("heading", "1 One"), ("paragraph", text), ("table", "a b\n1 2")]
    document = make_document(blocks)
    data = readalong([(0, 0, 5), (1, 0, 20), (1, 21, len(text)), (2, 0, 7)])
    view = build_view(document, record(chunks=4, made_with=THIS), data, steps_with())
    paragraph, table = view.chapters[0].blocks
    assert paragraph.pieces[0].text == "A result was seen."  # joined, as the voice read it
    assert table.notice
    assert all(piece.parts == () for block in (paragraph, table) for piece in block.pieces)
    # the panel counts what the page shows: the notice box, not the join (#462)
    counts = {c.category: c.count for c in view.changes}
    assert counts["characters"] == 0
    assert counts["tables-and-figures"] == 1


def test_page_furniture_is_never_shown_but_its_removal_is_counted() -> None:
    """#489: the sheet is the text without its furniture, as it is heard, so the
    furniture step's removal counts although no block of it is drawn."""
    document = make_document(
        [("heading", "1 One"), ("furniture", "Journal of Things 12"), ("paragraph", TEXT)]
    )
    data = readalong([(0, 0, 5), (2, *FIRST), (2, *SECOND)])
    view = build_view(document, record(chunks=3, made_with=THIS), data, steps_with())
    chapter = view.chapters[0]
    assert chapter.title_block is not None
    assert [chapter.title_block.index, *(b.index for b in chapter.blocks)] == [0, 2]
    assert {c.category: c.count for c in view.changes}["page-furniture"] == 1


def test_a_notice_box_counts_once_and_the_edits_inside_its_text_do_not() -> None:
    """#489: a placeholder read as its notice draws the box, not its
    text. Today's run sets aside every other edit in a placeholder's text (searched: each
    stage, REMOVE, PAUSE and an insert, at its start, inside and at its end), so the guard
    is pinned on `_shown` itself with the edit the run would have to accept."""
    table = "a b\n1 2"

    class _InTable(TextStep):
        id = "test-in-table"
        languages = ("*",)
        category = Category.CITATIONS
        stage = Stage.INLINE

        def find(self, document: Document, context: StepContext) -> list[Edit]:
            return [
                Edit(Span(n, 0, 3), EditKind.REMOVE, "a test edit", self.id)
                for n, block in enumerate(document.blocks)
                if block.text == table
            ]

    document = make_document([("heading", "1 One"), ("table", table)])
    data = readalong([(0, 0, 5), (1, 0, 7)])
    view = build_view(document, record(chunks=2, made_with=THIS), data, steps_with(_InTable()))
    assert view.chapters[0].blocks[0].notice
    counts = {c.category: c.count for c in view.changes}
    assert counts["tables-and-figures"] == 1
    assert counts["citations"] == 0
    inside = _InTable().find(document, StepContext("en"))[0]
    assert not _shown(document, inside, {1}, ())
    notice = Edit(Span(1, 0, 7), EditKind.REPLACE, "a notice", "table-figure-notices", "A table.")
    assert _shown(document, notice, {1}, ())
    assert _shown(document, inside, (), ())  # read as printed: the cut is drawn


def test_only_the_removal_of_page_furniture_counts() -> None:
    """#489: the furniture rule is its own, not a side effect of the whole-block
    rule: no other edit in a furniture block is counted, whole or not."""
    document = make_document([("paragraph", "Text."), ("furniture", "Journal of Things 12")])
    cut = Edit(Span(1, 0, 7), EditKind.REMOVE, "a part", "test")
    said = Edit(Span(1, 0, 7), EditKind.REPLACE, "a reading", "test", "Paper")
    assert _shown(document, cut, (), ())
    assert not _shown(document, said, (), ())


def test_a_moved_note_counts_only_when_the_audiobook_read_it_at_its_mark() -> None:
    """#489: a footnote move counts when the read-along reads the note
    at its mark (#213); an audiobook that read it where printed shows it there, unmoved."""
    document = make_document(
        [
            ("heading", "1 One"),
            ("paragraph", "It works.1 It holds."),
            ("heading", "2 Two"),
            ("footnote", "1 A note."),
            ("paragraph", "More."),
        ],
        sections=[Section("1 One", 1, 0, 2), Section("2 Two", 1, 2, 5)],
    )
    chapters = (("One", 0), ("Two", 4))
    at_mark = [(0, 0, 5), (1, 0, 9), (3, 0, 9), (1, 11, 20), (2, 0, 5), (4, 0, 5)]
    printed = [(0, 0, 5), (1, 0, 9), (1, 11, 20), (2, 0, 5), (3, 0, 9), (4, 0, 5)]
    counts = {}
    for name, spans, owners in (
        ("at mark", at_mark, [0, 0, 0, 0, 1, 1]),
        ("printed", printed, [0, 0, 0, 1, 1, 1]),
    ):
        data = readalong(spans, chapters if name == "at mark" else (("One", 0), ("Two", 3)), owners)
        view = build_view(
            document, record(chunks=6, made_with=THIS), data, [*BUILT_IN_STEPS, _Mover()]
        )
        counts[name] = {c.category: c.count for c in view.changes}["footnotes"]
    assert counts == {"at mark": 1, "printed": 0}


def test_a_cut_between_sentences_is_struck_where_it_stands() -> None:
    view = listen(_Edits(Category.CITATIONS, (FIRST[1], SECOND[0], EditKind.REMOVE, "")))
    gap = view.chapters[0].blocks[0].pieces[1]
    assert gap.element is None
    assert gap.parts == (Part(" ", "cut"),)


# ---- the panel's Changes (#393, D-665 conflict 3) --------------------------------------


def test_changes_say_each_category_as_the_audiobook_was_made_and_count_its_edits() -> None:
    view = listen(*citation_and_unit(), switched_off=frozenset({"footnote-texts"}))
    changes = {change.category: change for change in view.changes}
    assert list(changes) == [str(category) for category in Category]
    assert changes["citations"] == ChangeView("citations", True, 1)
    assert changes["numbers-and-units"] == ChangeView("numbers-and-units", True, 1)
    assert changes["abbreviations"] == ChangeView("abbreviations", True, 0)
    assert not changes["footnote-texts"].on
    assert changes["links"].count == 0


def test_changes_say_a_kind_skipped_silently_and_count_no_item_of_it() -> None:
    """#2328: its category is on, but its items are no shown changes: nothing is read in
    their place."""
    document = make_document([("heading", "1 One"), ("table", "a b\n1 2"), ("code", "x()")])
    silent = frozenset({"tables-and-figures"})
    data = readalong([(0, 0, 5), (2, 0, 3)])
    view = build_view(document, record(chunks=2, made_with=THIS, skipped_silently=silent), data)
    changes = {change.category: change for change in view.changes}
    assert changes["tables-and-figures"] == ChangeView("tables-and-figures", True, 0, silent=True)
    assert changes["code"] == ChangeView("code", True, 1)
    assert [change.category for change in view.changes if change.silent] == ["tables-and-figures"]
    # another version's audiobook still says how the kind was made, and counts nothing
    other = build_view(document, record(chunks=2, made_with="1.0.0", skipped_silently=silent), data)
    changes = {change.category: change for change in other.changes}
    assert changes["tables-and-figures"] == ChangeView(
        "tables-and-figures", True, None, silent=True
    )


def test_an_edit_in_a_chapter_left_out_is_not_counted() -> None:
    document = make_document(
        [("heading", "Results"), ("paragraph", TEXT), ("heading", "Left out"), ("paragraph", TEXT)],
        sections=(Section("Results", 1, 0, 2), Section("Left out", 1, 2, 4)),
    )
    data = readalong([(0, 0, 7), (1, *FIRST)])
    view = build_view(
        document,
        record(chunks=2, made_with=THIS),
        data,
        steps_with(_Edits(Category.CITATIONS, (*CITATION, EditKind.REMOVE, ""))),
    )
    assert len(view.chapters) == 1  # the chapter left out is not shown (#472)
    assert {c.category: c.count for c in view.changes}["citations"] == 1  # not 2
    assert view.duration == data.duration


@pytest.mark.benchmark
def test_benchmark_the_view_of_a_thousand_page_book(benchmark) -> None:  # type: ignore[no-untyped-def]
    """`build_view` of the 1,000-page book with its marks (docs/baseline.md)."""
    document, data = long_book()
    played = record(chunks=len(data.chunks), made_with=THIS, switched_off=frozenset())
    view = benchmark.pedantic(
        build_view, (document, played, data, list(BUILT_IN_STEPS)), rounds=3, iterations=1
    )
    assert view.marked
    assert len(view.chapters) == CHAPTERS  # each heading is its chapter's title
    assert sum(len(chapter.blocks) for chapter in view.chapters) == PAGES * PARAGRAPHS


@pytest.mark.benchmark
def test_benchmark_a_second_view_of_a_thousand_page_book(benchmark) -> None:  # type: ignore[no-untyped-def]
    """`build_view` of the 1,000-page book again, with the settled run kept (#443)."""
    document, data = long_book()
    played = record(chunks=len(data.chunks), made_with=THIS, switched_off=frozenset())
    runs = StepRuns()
    source = ("book", "its document", "its audiobook")

    def again() -> PlayerView:
        run = runs.settled(source, document, played.switched_off, BUILT_IN_STEPS)
        return build_view(document, played, data, list(BUILT_IN_STEPS), settled=run)

    first = again()
    view = benchmark.pedantic(again, rounds=3, iterations=1)
    assert view == first
    assert len(view.chapters) == CHAPTERS


# ---- the settled run kept between loads (#443) -----------------------------------------


class _Counted(_Edits):
    """A citation cut that counts the runs it took part in."""

    def __init__(self, plugin: PluginInfo | None = None) -> None:
        super().__init__(Category.CITATIONS, (*CITATION, EditKind.REMOVE, ""))
        self.runs = 0
        if plugin is not None:
            self.plugin = plugin

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        self.runs += 1
        return super().find(document, context)


SOURCE = ("doc-1", "its document.json", "its audiobook")


def plugin(version: str) -> PluginInfo:
    return PluginInfo("test-citations", Category.CITATIONS, "sci2audio-test", version, "t:s")


def test_a_second_load_with_the_same_key_reuses_the_run() -> None:
    counted = _Counted()
    runs = StepRuns()
    first = runs.settled(SOURCE, paper(), frozenset(), steps_with(counted))
    assert runs.settled(SOURCE, paper(), frozenset(), steps_with(counted)) is first
    assert counted.runs == 1


@pytest.mark.parametrize(
    "source",
    [
        ("doc-2", *SOURCE[1:]),  # another document
        (SOURCE[0], "document.json laid out again", SOURCE[2]),  # the document changed
        (*SOURCE[:2], "a new audiobook"),  # its audiobook's stamp changed
    ],
)
def test_the_run_is_made_again_when_the_document_or_its_audiobook_changes(
    source: tuple[str, ...],
) -> None:
    counted = _Counted()
    runs = StepRuns()
    runs.settled(SOURCE, paper(), frozenset(), steps_with(counted))
    runs.settled(source, paper(), frozenset(), steps_with(counted))
    assert counted.runs == 2


def test_the_run_is_made_again_when_the_switched_off_categories_change() -> None:
    counted = _Counted()
    runs = StepRuns()
    runs.settled(SOURCE, paper(), frozenset(), steps_with(counted))
    runs.settled(SOURCE, paper(), frozenset({"links"}), steps_with(counted))
    assert counted.runs == 2


def test_two_audiobooks_one_made_with_skip_silently_never_share_a_run() -> None:
    """#2328: the choice is part of the key, so neither book is drawn with the other's run."""
    document = make_document([("paragraph", "See it."), ("code", "x()")])
    runs = StepRuns()
    silent = frozenset({"code"})

    def settled(**kinds: frozenset[str]) -> Any:
        return runs.settled(SOURCE, document, frozenset(), BUILT_IN_STEPS, **kinds)

    said, unsaid = settled(), settled(skipped_silently=silent)
    assert len(runs) == 2
    assert said.run.edits(Status.SKIPPED_SILENTLY) == ()
    assert [edit.span.block for edit in unsaid.run.edits(Status.SKIPPED_SILENTLY)] == [1]
    assert settled(skipped_silently=frozenset()) is said
    assert settled(skipped_silently=silent) is unsaid
    settled(skipped_silently=frozenset({"formulas"}))
    assert len(runs) == 3


def test_two_audiobooks_made_with_different_footnote_hints_never_share_a_run() -> None:
    """#2335: no hint of its own, an empty one and the user's words are three runs."""
    document = make_document([Block(BlockKind.FOOTNOTE, "1 A note.", label="1")])
    runs = StepRuns()

    def settled(**hint: str | None) -> Any:
        return runs.settled(SOURCE, document, DEFAULT_SWITCHED_OFF, BUILT_IN_STEPS, **hint)

    def said(kept: Any) -> list[str]:
        return [edit.replacement for edit in kept.run.accepted if edit.kind is EditKind.REPLACE]

    plain, empty = settled(), settled(footnote_hint="")
    own = settled(footnote_hint="Note {number}.")
    assert len(runs) == 3
    assert [said(kept) for kept in (plain, empty, own)] == [["Footnote 1."], [], ["Note 1."]]
    assert settled(footnote_hint=None) is plain
    assert settled(footnote_hint="") is empty
    assert settled(footnote_hint="Note {number}.") is own


def test_the_run_is_made_again_when_the_step_set_changes() -> None:
    counted = _Counted()
    runs = StepRuns()
    runs.settled(SOURCE, paper(), frozenset(), steps_with(counted))
    without = runs.settled(SOURCE, paper(), frozenset(), BUILT_IN_STEPS)
    assert not any(edit.step == counted.id for edit in without.run.accepted)
    runs.settled(SOURCE, paper(), frozenset(), steps_with(counted))
    assert counted.runs == 1  # its own key is still kept


def test_the_run_is_made_again_when_a_plugins_version_changes() -> None:
    old, new = _Counted(plugin("1.0")), _Counted(plugin("1.1"))
    runs = StepRuns()
    runs.settled(SOURCE, paper(), frozenset(), steps_with(old))
    runs.settled(SOURCE, paper(), frozenset(), steps_with(new))
    assert (old.runs, new.runs) == (1, 1)


def test_the_run_is_made_again_when_the_sci2audio_version_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    counted = _Counted()
    runs = StepRuns()
    runs.settled(SOURCE, paper(), frozenset(), steps_with(counted))
    monkeypatch.setattr(player, "__version__", "99.0.0")
    runs.settled(SOURCE, paper(), frozenset(), steps_with(counted))
    assert counted.runs == 2


def test_the_kept_runs_are_bounded_and_the_least_recently_used_goes_first() -> None:
    counted = _Counted()
    runs = StepRuns(size=2)
    a, b, c = ("doc-a", "x", "y"), ("doc-b", "x", "y"), ("doc-c", "x", "y")
    for source in (a, b, a, c):  # c pushes out b, the one used longest ago
        runs.settled(source, paper(), frozenset(), steps_with(counted))
    assert len(runs) == 2
    assert counted.runs == 3
    runs.settled(a, paper(), frozenset(), steps_with(counted))
    assert counted.runs == 3
    runs.settled(b, paper(), frozenset(), steps_with(counted))
    assert counted.runs == 4


def test_the_view_is_the_same_with_and_without_the_kept_run() -> None:
    steps = steps_with(*citation_and_unit())
    data = readalong([(0, 0, 9), (1, *FIRST), (1, *SECOND)])
    played = record(chunks=3, made_with=THIS, switched_off=frozenset({"footnote-texts"}))
    runs = StepRuns()
    views = [
        build_view(
            paper(),
            played,
            data,
            steps,
            settled=runs.settled(SOURCE, paper(), played.switched_off, steps),
        )
        for _ in range(2)
    ]
    assert len(runs) == 1
    assert views[0] == views[1] == build_view(paper(), played, data, steps)
    assert views[0].marked


# ---- the page, after a real audio job ----------------------------------------------------

pytestmark = pytest.mark.usefixtures("offline")


def page_of(client: Any, doc: str, **cookies: str) -> str:
    for name, value in cookies.items():
        client.cookies.set(f"sci2audio-{name}", value)
    response = client.get(f"/documents/{doc}/listen")
    assert response.status_code == 200
    return str(response.text)


def made_with(config: Any, doc: str, version: str) -> None:
    path = work_of(config, doc) / "audio.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["sci2audio"] = version
    path.write_text(json.dumps(data), encoding="utf-8")


def test_the_page_draws_the_audiobooks_marks_and_ignores_todays_switches(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        doc = make(client)["doc"]["id"]
        cut = '<s class="cut"> (Smith, 2020)</s>'
        assert cut in page_of(client, doc)
        assert 'id="marks-note"' not in page_of(client, doc)
        # the switch moves for the next audiobook: this one keeps its marks (D-665)
        saved = client.put("/api/v1/settings", json={"switched_off": ["citations"]})
        assert saved.status_code == 200, saved.text
        assert cut in page_of(client, doc)


def test_another_versions_audiobook_says_why_it_is_not_marked(tmp_path: Path) -> None:
    client, config = server(tmp_path)
    with client:
        doc = make(client)["doc"]["id"]
        made_with(config, doc, "0.9.0")
        page = page_of(client, doc)
        assert 'class="cut"' not in page
        assert "Things happen (Smith, 2020) and more." in page
        note = re.search(r'<p class="marks-note" id="marks-note">(.*?)</p>', page, re.S)
        assert note is not None
        assert "Made with sci2audio 0.9.0: the changes are not marked" in note[1]
        assert f'<a href="/documents/{doc}">Make the audiobook again to see them.</a>' in note[1]
        assert 'class="chg-count"' not in page  # no counts without the marks
        german = page_of(client, doc, language="de")
        assert "Erstellt mit sci2audio 0.9.0: Die Änderungen sind hier nicht" in german
        assert "Erstellen Sie das Hörbuch neu, um sie zu sehen." in german


def marks_note(page: str) -> str:
    note = re.search(r'<p class="marks-note" id="marks-note">(.*?)</p>', page, re.S)
    assert note is not None
    return html.unescape(note[1])


def test_an_audiobook_whose_record_names_no_version_says_an_earlier_one_made_it(
    tmp_path: Path,
) -> None:
    """#2346: the mark and the D-704b note are one line; a record naming no version was
    made by an earlier sci2audio (#2344 decisions 2, 3), and the page has no "?"."""
    client, config = server(tmp_path)
    with client:
        doc = make(client)["doc"]["id"]
        path = work_of(config, doc) / "audio.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["sci2audio"]
        path.write_text(json.dumps(data), encoding="utf-8")
        page = page_of(client, doc)
        assert page.count('id="marks-note"') == 1
        note = marks_note(page)
        assert note.startswith(
            "Made with an earlier version of sci2audio: the changes are not marked on the text"
        ), note
        assert "?" not in note
        assert f'<a href="/documents/{doc}">Make the audiobook again to see them.</a>' in note
        german = marks_note(page_of(client, doc, language="de"))
        assert german.startswith(
            "Erstellt mit einer früheren Version von sci2audio: Die Änderungen sind hier nicht"
        ), german
        assert "?" not in german


@pytest.mark.parametrize("language", ["en", "de"])
def test_a_command_line_book_still_growing_names_no_version_in_its_marks_note(
    tmp_path: Path, language: str
) -> None:
    """#2346: a stopped conversion's records keep no version, so its marks note names none
    and claims no earlier one: "earlier" could be false for a run of this version."""
    job, _source, _cli = command_line(tmp_path, stop_in=TITLES[1])
    bench = Bench(tmp_path / "server", outside=(job,))
    bench.client.cookies.set("sci2audio-language", language)
    page = bench.client.get(f"/documents/{job.id}/listen").text
    assert "growing" in player_data(page)
    note = marks_note(page)
    assert note
    for claim in ("?", "earlier", "früher", "Made with", "Erstellt mit"):
        assert claim not in note, note


def test_the_panel_the_dock_and_the_outline(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        doc = make(client)["doc"]["id"]
        page = page_of(client, doc)
        data = re.search(r'<script id="player-data" type="application/json">(.*?)</script>', page)
        assert data is not None
        chapters = json.loads(data[1])["chapters"]
        duration = float(re.findall(r'id="timeline" min="0" max="([0-9.]+)"', page)[0])
        # one tick per chapter start after the first, at its share of the book
        ticks = re.findall(r'<line x1="([0-9.]+)%" x2="\1%"', page)
        assert [float(t) for t in ticks] == pytest.approx(
            [c["start"] / duration * 100 for c in chapters[1:]], abs=0.001
        )
        assert re.search(r'id="clock" class="clock">0:00 of 0:\d\d</span>', page)
        outline = re.findall(
            r'<span class="ot">([^<]*)</span><span class="oc">([^<]*)</span>', page
        )
        assert [title for title, _ in outline] == ["Introduction", "Methods"]
        assert outline[0][1] == "0:00"
        # Changes: read-only, each category's state and count, and the way to Prepare
        assert 'role="switch"' not in page.split('id="panel-changes"')[1].split("</div>")[0]
        assert re.search(r'<span class="chg-name">Citations[^<]*</span>', page)
        assert '<span class="chg-count">1 change</span>' in page
        assert f'<a href="/documents/{doc}">Open Prepare</a>' in page
        # every button player.js wires is drawn disabled (#350, #427)
        for button in re.findall(r"<button[^>]*>", page.split('id="dock"')[1]):
            if "back-to-reading" not in button:
                assert " disabled" in button, button


def test_focus_listening_is_drawn_hidden_with_its_buttons_disabled(tmp_path: Path) -> None:
    """#394: Focus is a mode of the page, drawn hidden; its stage is filled by player.js."""
    client, _config = server(tmp_path)
    with client:
        doc = make(client)["doc"]["id"]
        page = page_of(client, doc)
        assert re.search(
            r'<button type="button" class="sm" id="focus-on" aria-keyshortcuts="F" disabled>',
            page,
        )
        assert 'aria-keyshortcuts="P"' in page.split('id="panel-toggle"')[1].split(">")[0]
        view = page.split('<section class="focus-view" id="focus-view"')[1].split("</section>")[0]
        assert view.startswith(' aria-label="Focus listening" tabindex="-1" hidden>')
        assert re.search(r'id="focus-off" aria-keyshortcuts="Escape" disabled>', view)
        assert '<span id="focus-chapter" lang="en">Introduction</span>' in view
        assert '<div class="focus-stage" lang="en">' in view
        for empty in (
            'id="focus-prev"></p>',
            '<span id="focus-now"></span>',
            'id="focus-next"></p>',
        ):
            assert empty in view
        # the view comes after the sheet, so the sheet's status line stays above it
        assert page.index('id="message"') < page.index('id="focus-view"')


def test_the_pane_and_the_strip_offer_g_and_b_only_while_the_keys_are_on(tmp_path: Path) -> None:
    """#2319, spec #2294 decision 20: G folds the figures pane and brings it back, B the
    footnote strip; both buttons of each, its Minimise and its bar's, offer the key, and
    neither does with the keys switched off."""
    client, _config = server(tmp_path)
    with client:
        doc = make(client)["doc"]["id"]

        def buttons(page: str, area: str) -> list[str]:
            section = page.split(f'id="{area}"')[1].split("</section>")[0]
            found = re.findall(r'<button type="button" class="icon-btn area-[a-z]+"[^>]*>', section)
            assert len(found) == 2, found
            return found

        page = page_of(client, doc)
        for area, letter in (("figures", "G"), ("footnotes", "B")):
            for button in buttons(page, area):
                assert f'aria-keyshortcuts="{letter}"' in button, button
        off = page_of(client, doc, keys="off")
        for area in ("figures", "footnotes"):
            for button in buttons(off, area):
                assert "aria-keyshortcuts" not in button, button


def test_the_view_button_is_drawn_disabled_with_its_menu_closed(tmp_path: Path) -> None:
    """#2320, spec #2294 decision 21: the sheet's top row holds a View button beside Focus
    and the side panel's toggle, drawn disabled (#350) with its menu closed. The menu holds
    the figures pane, the footnote strip and the side panel as switches drawn in the state
    the page is drawn in, Focus listening, Reset layout (#2322), which has no key, and a link
    to Settings; each other item offers its key only while the keys are on, in English and
    German."""
    client, _config = server(tmp_path)
    with client:
        doc = make(client)["doc"]["id"]

        def parts(page: str) -> tuple[str, str, list[str]]:
            top = page.split('<div class="sheet-top">')[1].split('id="panel-toggle"')[0]
            assert top.index('id="view-button"') < top.index('id="focus-on"')
            button = re.findall(r'<button[^>]*id="view-button"[^>]*>', top)
            assert len(button) == 1, top
            menu = top.split('id="view-menu"')[1].split("</ul>")[0]
            item = r'<(?:button|a) [^>]*role="menuitem[a-z]*"[^>]*>.*?</(?:button|a)>'
            items = re.findall(item, menu)
            return button[0], menu, items

        def shown(page: str, area: str) -> str:
            section = page.split(f'id="{area}"')[0].rsplit("<section", 1)[1]
            return "false" if "minimised" in section else "true"

        page = page_of(client, doc)
        button, menu, items = parts(page)
        assert button == (
            '<button type="button" class="sm" id="view-button" aria-haspopup="menu"'
            ' aria-expanded="false" aria-controls="view-menu" disabled>'
        )
        assert ' role="menu" aria-labelledby="view-button" hidden>' in menu
        assert len(items) == 6, items
        expected = (
            ("figures", "menuitemcheckbox", shown(page, "figures"), "G", "Figures pane"),
            ("footnotes", "menuitemcheckbox", shown(page, "footnotes"), "B", "Footnote strip"),
            ("panel", "menuitemcheckbox", "false", "P", "Side panel"),
            ("focus", "menuitem", None, "F", "Focus listening"),
        )
        for item, (view, role, checked, letter, label) in zip(items, expected, strict=False):
            assert f'role="{role}"' in item, item
            assert f'data-view="{view}"' in item, item
            assert 'tabindex="-1"' in item, item
            assert " disabled>" in item, item  # until player.js wires it (#350)
            if checked is None:
                assert "aria-checked" not in item, item
            else:
                assert f'aria-checked="{checked}"' in item, item
            assert f'aria-keyshortcuts="{letter}"' in item, item
            assert f'<span class="view-label">{label}</span>' in item, item
            assert f'<span class="view-key" aria-hidden="true"><kbd>{letter}</kbd></span>' in item
        reset, settings = items[4:]
        assert 'role="menuitem" data-view="reset" tabindex="-1" disabled>' in reset, reset
        assert '<span class="view-label">Reset layout</span>' in reset
        assert "view-key" not in reset
        assert settings.startswith('<a role="menuitem" href="/settings" tabindex="-1"'), settings
        assert "Settings…" in settings
        assert "View" in page.split('id="view-button"')[1].split("</button>")[0]

        off = page_of(client, doc, keys="off")
        _button, menu, items = parts(off)
        assert len(items) == 6
        assert "aria-keyshortcuts" not in menu
        assert "<kbd>" not in menu

        client.cookies.set("sci2audio-language", "de")
        german = page_of(client, doc, keys="on")
        _button, _menu, items = parts(german)
        labels = ("Abbildungsbereich", "Fußnotenstreifen", "Seitenleiste", "Fokus-Hören")
        for item, label in zip(
            items, (*labels, "Layout zurücksetzen", "Einstellungen …"), strict=True
        ):
            assert label in item, item
        assert "Ansicht" in german.split('id="view-button"')[1].split("</button>")[0]


def test_focus_has_a_view_button_of_its_own_with_the_keys_on_or_off(tmp_path: Path) -> None:
    """#2323, spec #2294 decisions 21 and 24: the Focus view's top row holds a View button
    beside Close, drawn disabled (#350) with its menu closed: the figures pane and the
    footnote strip as switches in the state the page is drawn in, Leave Focus listening and a
    link to Settings. The side panel is not in it, as P does nothing in Focus. With the keys
    off the button stays, and only Esc is offered, which leaves Focus either way (#394)."""
    client, _config = server(tmp_path)
    with client:
        doc = make(client)["doc"]["id"]

        def parts(page: str) -> tuple[str, list[str]]:
            view = page.split('id="focus-view"')[1].split("</section>")[0]
            top = view.split('<div class="focus-stage"')[0]
            assert top.index('id="focus-view-button"') < top.index('id="focus-off"')
            assert (
                '<button type="button" class="sm" id="focus-view-button" aria-haspopup="menu"'
                ' aria-expanded="false" aria-controls="focus-view-menu" disabled>'
            ) in top
            menu = top.split('id="focus-view-menu"')[1].split("</ul>")[0]
            assert ' role="menu" aria-labelledby="focus-view-button" hidden>' in menu
            item = r'<(?:button|a) [^>]*role="menuitem[a-z]*"[^>]*>.*?</(?:button|a)>'
            return menu, re.findall(item, menu)

        def shown(page: str, area: str) -> str:
            section = page.split(f'id="{area}"')[0].rsplit("<section", 1)[1]
            return "false" if "minimised" in section else "true"

        page = page_of(client, doc)
        _menu, items = parts(page)
        assert len(items) == 4, items
        for item, area, letter, label in (
            (items[0], "figures", "G", "Figures pane"),
            (items[1], "footnotes", "B", "Footnote strip"),
        ):
            assert (
                f'role="menuitemcheckbox" data-view="{area}" tabindex="-1"'
                f' aria-checked="{shown(page, area)}" aria-keyshortcuts="{letter}" disabled>'
            ) in item, item
            assert f'<span class="view-label">{label}</span>' in item, item
        assert (
            'role="menuitem" data-view="leave" tabindex="-1" aria-keyshortcuts="F Escape" disabled>'
        ) in items[2], items[2]
        assert "Leave Focus listening" in items[2]
        assert "<kbd>F</kbd> <kbd>Esc</kbd>" in items[2]
        assert items[3].startswith('<a role="menuitem" href="/settings" tabindex="-1"'), items[3]

        menu, items = parts(page_of(client, doc, keys="off"))
        assert len(items) == 4
        assert re.findall(r'aria-keyshortcuts="([^"]*)"', menu) == ["Escape"]
        assert re.findall(r"<kbd>([^<]*)</kbd>", menu) == ["Esc"]

        client.cookies.set("sci2audio-language", "de")
        menu, _items = parts(page_of(client, doc, keys="on"))
        labels = re.findall(r'<span class="view-label">([^<]*)</span>', menu)
        assert labels == [
            "Abbildungsbereich",
            "Fußnotenstreifen",
            "Fokus-Hören verlassen",
            "Einstellungen …",
        ]


def test_the_side_panel_is_drawn_closed(tmp_path: Path) -> None:
    """#2302, spec #2294 decision 23: the side panel stays closed until P, at every width,
    so its button is drawn as one that shows it."""
    client, _config = server(tmp_path)
    with client:
        doc = make(client)["doc"]["id"]
        page = page_of(client, doc)
        toggle = page.split('id="panel-toggle"')[1].split(">")[0]
        assert 'aria-expanded="false"' in toggle
        assert 'aria-label="Show the side panel"' in toggle
        assert 'title="Show the side panel"' in toggle


def test_the_sentence_is_announced_only_when_switched_on(tmp_path: Path) -> None:
    client, _config = server(tmp_path)
    with client:
        doc = make(client)["doc"]["id"]
        page = page_of(client, doc)
        assert 'aria-live="polite"' not in page.split('id="text"')[0].split('id="message"')[1]
        assert 'id="reading"' not in page
        assert 'data-announce="on"' not in page
        on = page_of(client, doc, announce="on")
        assert '<p id="reading" class="visually-hidden" aria-live="polite"></p>' in on
        assert 'data-announce="on"' in on


def test_the_marks_stay_in_the_audiobooks_language_after_a_new_analysis(tmp_path: Path) -> None:
    """#444: the run behind the marks is rebuilt from `document.json`, which
    only the audio job writes, beside `audio.json` and from the same document. An analysis
    in another language afterwards changes neither, so the marks stay those of the audio."""
    from test_layout_language import german_pdf

    client, config = server(tmp_path)
    with client:
        doc = make(client, german_pdf(), "studie.pdf", language="en")["doc"]["id"]
        work = work_of(config, doc)
        before = {name: (work / name).read_bytes() for name in ("audio.json", "document.json")}
        assert json.loads(before["document.json"])["language"] == "en"
        page = page_of(client, doc)
        body = {"kind": "script", "document": doc, "settings": {"language": ""}}
        job = client.post("/api/v1/jobs", json=body).json()
        final = json.loads(events(client, job["id"])[-1][1])
        assert final["state"] == "done", final
        report = client.get(f"/api/v1/documents/{doc}/report").json()
        assert report["language"].startswith("de")  # the analysis is German now
        after = {name: (work / name).read_bytes() for name in before}
        assert after == before
        # the text, its marks and the Changes panel are those of the English audio (Focus
        # listening's top line names the document as the dock does, from today's analysis)
        again = page_of(client, doc)
        for start, end in (('id="text"', "</article>"), ('id="context"', "</main>")):
            assert again.split(start)[1].split(end)[0] == page.split(start)[1].split(end)[0]
        assert 'id="marks-note"' not in again


def text_of(page: str) -> str:
    return page.split('id="text"')[1].split("</article>")[0]


def test_a_second_load_of_the_page_reuses_the_run_until_the_document_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#443: the run behind the marks is kept on the server between loads of the page."""
    made: list[Document] = []
    run_steps = player.run_steps

    def counted(document: Document, *args: Any, **kwargs: Any) -> Any:
        made.append(document)
        return run_steps(document, *args, **kwargs)

    monkeypatch.setattr(player, "run_steps", counted)
    client, config = server(tmp_path)
    with client:
        doc = make(client)["doc"]["id"]
        first = page_of(client, doc)
        assert '<s class="cut"> (Smith, 2020)</s>' in first
        assert len(made) == 1
        assert text_of(page_of(client, doc)) == text_of(first)
        assert len(made) == 1
        # the same document written out anew (as a new audio job would) is read again
        path = work_of(config, doc) / "document.json"
        path.write_text(json.dumps(json.loads(path.read_text("utf-8")), indent=1), "utf-8")
        assert text_of(page_of(client, doc)) == text_of(first)
        assert len(made) == 2


SHOWING = (
    b"# Paper\n\nHere $x = y$ holds in the sentence.\n\n$$\nE = mc^2\n$$\n\n"
    b"| a | b |\n|---|---|\n| 1 | 2 |\n\n```\nprint(1)\n```\n\nThe end.\n"
)


def test_the_page_data_holds_a_show_event_for_every_placeholder(tmp_path: Path) -> None:
    """#2295: a real job's data block holds one `placed` event per formula, table and code
    block, at its first chunk, sorted by time; the maths inside a sentence shows none."""
    client, config = server(tmp_path)
    with client:
        made = make(client, SHOWING, "paper.md")
        assert made["job"]["state"] == "done", made["job"]
        doc = made["doc"]["id"]
        data = player_data(page_of(client, doc))
        document = player.load_document(work_of(config, doc))
        placeholders = [n for n, block in enumerate(document.blocks) if block.is_placeholder]
        assert {str(document.blocks[n].kind) for n in placeholders} == {
            "formula",
            "table",
            "code",
        }
        shows = data["shows"]
        assert [block for _, _, block, _ in shows] == placeholders
        assert [at for at, _, _, _ in shows] == sorted(at for at, _, _, _ in shows)
        for at, chunk, _block, reason in shows:
            assert reason == "placed"
            assert at == data["chunks"][chunk][0]


KINDS = ["code", "formulas", "tables-and-figures"]


def silent_box(page: str, block: int) -> str:
    found = re.search(rf'<div class="block notice silent beside" data-block="{block}">.*?</div>',
                      page, re.S)  # fmt: skip
    assert found is not None, f"no silent box for block {block}"
    return found[0]


@pytest.mark.parametrize(
    ("language", "names", "kinds", "state", "said"),
    [
        (
            "en",
            ["Formula", "Table", "Code block"],
            ["Formulas", "Tables and figures", "Code blocks"],
            "Skipped silently",
            "Spoken notice",
        ),
        (
            "de",
            ["Formel", "Tabelle", "Codeblock"],
            ["Formeln", "Tabellen und Abbildungen", "Codeblöcke"],
            "Still übersprungen",
            "Gesprochener Hinweis",
        ),
    ],
)
def test_an_audiobook_made_with_skip_silently_opens_with_its_items_beside(
    tmp_path: Path,
    language: str,
    names: list[str],
    kinds: list[str],
    state: str,
    said: str,
) -> None:
    """#2328: a real job that skipped every kind silently. Its Listen page opens; each item
    is a box that is no sentence, with its name, what it holds and a Shown beside button,
    and one placed event; the Changes tab names the kinds and counts nothing of them."""
    client, config = server(tmp_path)
    with client:
        made = make(client, SHOWING, "paper.md", skipped_silently=KINDS)
        assert made["job"]["state"] == "done", made["job"]
        doc = made["doc"]["id"]
        work = work_of(config, doc)
        audio = json.loads((work / "audio.json").read_text(encoding="utf-8"))
        chapters = json.loads((work / "chapters.json").read_text(encoding="utf-8"))
        assert audio["settings"]["skipped_silently"] == KINDS
        assert chapters["made"]["settings"]["skipped_silently"] == KINDS
        page = page_of(client, doc, language=language)
        document = player.load_document(work)
        blocks = [n for n, block in enumerate(document.blocks) if block.is_placeholder]
        data = player_data(page)
        assert [block for _, _, block, _ in data["shows"]] == blocks
        assert all(reason == "placed" for _, _, _, reason in data["shows"])
        assert said not in page
        assert "is skipped" not in page
        holds = ["E = mc^2", "a b 1 2", "print(1)"]
        for block, name, held in zip(blocks, names, holds, strict=True):
            box = silent_box(page, block)
            assert f'<span lang="{language}">{name}</span></p>' in box
            assert f'id="beside-{block}" data-block="{block}"' in box
            assert held in html.unescape(box)
            assert "<details>" not in box  # nothing else shows it: it stands open
            assert "data-chunk" not in box
            assert "unread-tag" not in box
        rows = re.findall(r'<li class="chg silent">.*?</li>', page, re.S)
        assert len(rows) == 3
        for row, kind in zip(rows, kinds, strict=True):
            assert f'<span class="chg-name">{kind}</span>' in row  # without "with a notice"
            assert state in row
            assert "chg-count" not in row


NOTED = b"# Paper\n\nIt works.[^a] It holds.\n\n[^a]: A short note.\n"


def test_the_page_data_names_each_note_s_mark_sentence_hint_and_text(tmp_path: Path) -> None:
    """#2306: in a real job the note is read after "It works.": its event is at that
    sentence, its hint ("Footnote 1.", put before the note) is a chunk of its own and its
    text the chunk after it."""
    client, config = server(tmp_path)
    with client:
        made = make(client, NOTED, "paper.md")
        assert made["job"]["state"] == "done", made["job"]
        doc = made["doc"]["id"]
        data = player_data(page_of(client, doc))
        document = player.load_document(work_of(config, doc))
        (block,) = [n for n, b in enumerate(document.blocks) if b.kind is BlockKind.FOOTNOTE]
        (note,) = data["notes"]
        assert {k: note[k] for k in ("block", "mark", "shared", "left_out")} == {
            "block": block,
            "mark": document.blocks[block].label,
            "shared": False,
            "left_out": False,
        }
        hint = note["hint"]
        assert (note["first"], note["last"]) == (hint + 1, hint + 1)
        at, chunk, shown_block, reason = note["show"]
        assert (chunk, shown_block, reason) == (hint - 1, block, "placed")
        assert at == data["chunks"][chunk][0]


@pytest.mark.usefixtures("voices_installed")
def test_the_page_offers_no_place_of_the_book_a_regenerate_is_replacing(tmp_path: Path) -> None:
    """#2350: the position is kept with the settings-only key of before #2348, which the partly
    new book counts as its own too; at that time it reads another sentence. The old book
    offered it until the Regenerate started, the new one offers it moved."""
    from test_web_regenerate import kept_with_todays_key

    shelf = kept_with_todays_key(tmp_path)
    assert 'id="resume"' in shelf.page()
    before = shelf.position()
    shelf.stopped(regenerate=True)
    assert json.loads(before)["audiobook"] in shelf.book().stamps
    assert 'id="resume"' not in shelf.page()
    assert shelf.position() == before
    shelf.regenerated()
    assert 'id="resume"' in shelf.page()


# ---- the interface's words on the sheet name the interface's language (#2460) --------------

# an English EPUB with a reading ("ms"), a cut, printed pages at and inside a block, a code
# block the figures pane shows and a reference list the voice leaves out
LANGUAGES_PAPER = (
    '<section epub:type="chapter"><span epub:type="pagebreak" id="pg-1" title="1"/>'
    "<h1>1 Results</h1>"
    "<p>It took 5 ms in all. They happen (Smith, 2020) and more"
    ' <span epub:type="pagebreak" id="pg-2" title="2"/>on the next page.</p>'
    "<pre><code>def f():\n    return 1</code></pre>"
    "<p>Text after it.</p>"
    "<h2>References</h2><ol><li>A. Smith. A book. 2020.</li></ol>"
    "</section>"
)


@pytest.mark.parametrize(
    ("language", "words"),
    [
        ("en", ("Page", "(read as “", "”)", "Not read:", "Shown beside")),
        ("de", ("Seite", "(gelesen als „", "“)", "Nicht vorgelesen:", "Daneben gezeigt")),
    ],
)
def test_the_interface_s_words_on_the_sheet_name_its_language(
    tmp_path: Path, language: str, words: tuple[str, ...]
) -> None:
    """WCAG 3.1.2: a page mark, "(read as “…”)" around the words the voice said, the "Not
    read:" tag and a notice box's "Shown beside" button are the interface's words in the
    document's text. "(read as “…”)" names the interface's language for its frame only: the
    words in the quotes are the document's, which they keep from the sheet."""
    page_word, opened, closed, not_read, beside = words
    client, _config = server(tmp_path)
    with client:
        client.cookies.set("sci2audio-language", language)
        made = make(client, make_epub(LANGUAGES_PAPER), "paper.epub")
        assert made["job"]["state"] == "done", made["job"]
        page = client.get(f"/documents/{made['doc']['id']}/listen").text
    sheet = page.split('id="text"', 1)[1].split('id="footnotes"', 1)[0]
    assert sheet.startswith(' class="read-along" role="region"')
    assert ' lang="en">' in sheet.split("\n", 1)[0]  # the document's language around it all
    lang = f'lang="{language}"'
    assert f'<p class="page-mark" {lang}><span>{page_word} 1</span></p>' in sheet
    assert f'<span class="page-at" data-page="{page_word} 2" {lang}></span>' in sheet
    said = (
        f'<span class="said" title="[^"]*">ms</span><span class="visually-hidden">'
        f" <span {lang}>{re.escape(opened)}</span>milliseconds"
        f"<span {lang}>{re.escape(closed)}</span></span>"
    )
    assert re.search(said, sheet), sheet
    tags = re.findall(r'<span class="unread-tag"[^>]*>[^<]*</span>', sheet)
    assert tags == [f'<span class="unread-tag" {lang}>{not_read}</span>'] * 2
    button = rf'<button type="button" class="sm shown-beside" [^>]*{lang}[^>]*>{beside}</button>'
    assert re.search(button, sheet), sheet


@pytest.mark.parametrize(
    ("language", "found"),
    [("en", "Text found in the file"), ("de", "In der Datei gefundener Text")],
)
def test_the_text_under_a_silent_item_s_image_is_folded_under_the_interface_s_words(
    language: str, found: str
) -> None:
    """A box skipped silently stands in the document's text as a notice box does, so what
    opens its printed text names the interface's language too."""
    item = SimpleNamespace(code="", printed="E = mc^2", images=("crop",))
    source = '{% from "_listen_chapter.html" import words with context %}{{ words(item) }}'
    drawn = templates.env.from_string(source).render(t=strings(language), item=item)
    assert f'<details><summary lang="{language}">{found}</summary>' in drawn
    assert '<p class="printed">E = mc^2</p>' in drawn  # the document's own words
