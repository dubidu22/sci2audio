"""The report (UC-01) and the script text: fields, pages, formats."""

import json
import re
from dataclasses import replace
from typing import Any

from app_helpers import document_with
from chooser_helpers import MODEL, Brackets, FakeDecider, MemoryStore
from hypothesis import given
from hypothesis import strategies as st

from sci2audio.app import (
    JobSettings,
    Report,
    ScriptResult,
    build_report,
    prepare_script,
    record_form,
    report_data,
    report_markdown,
    script_text,
    shown_original,
)
from sci2audio.app.chooser import Chooser
from sci2audio.app.report import FORMAT, VERSION, document_language, report_language
from sci2audio.core import (
    Block,
    BlockKind,
    Content,
    Document,
    Edit,
    EditKind,
    Page,
    Part,
    Section,
    Source,
    SourceFormat,
    Span,
    TextLine,
    TextRun,
)
from sci2audio.testing import make_document
from sci2audio.textprep import Category, CodeNoticeStep, Stage, StepContext, TextStep
from sci2audio.textprep.characters import UnicodeStep
from sci2audio.textprep.hyphens import LineEndHyphenStep


class Fixed(TextStep):
    languages = ("en",)

    def __init__(self, step_id, edits, category=Category.CITATIONS):  # type: ignore[no-untyped-def]
        self.id = step_id
        self.stage = Stage.INLINE
        self.category = category
        self.edits = [replace(edit, step=step_id) for edit in edits]

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return list(self.edits)


def two_pages() -> Document:
    """A heading and a paragraph on page 1 (printed "vii"), a paragraph across pages 1 and 2
    (printed "8"), a reference list on page 2."""
    lines = [
        TextLine("a", (TextRun("1 Intro"),)),
        TextLine("b", (TextRun("First [1] and | *odd*."),)),
        TextLine("c", (TextRun("Runs on"),)),
        TextLine("d", (TextRun("to page two [2]."),)),
        TextLine("e", (TextRun("References"),)),
        TextLine("f", (TextRun("[1] A. 2020."),)),
    ]
    content = Content(
        Source("two.pdf", SourceFormat.PDF, sha256="ab" * 32),
        (Page(1, tuple(lines[:3])), Page(2, tuple(lines[3:]))),
    )
    blocks = (
        Block(BlockKind.HEADING, "1 Intro", (Part("a"),), label="1"),
        Block(BlockKind.PARAGRAPH, "First [1] and | *odd*.", (Part("b"),)),
        Block(BlockKind.PARAGRAPH, "Runs on\nto page two [2].", (Part("c"), Part("d", 8))),
        Block(BlockKind.HEADING, "References", (Part("e"),)),
        Block(BlockKind.PARAGRAPH, "[1] A. 2020.", (Part("f"),)),
    )
    sections = (Section("1 Intro", 1, 0, 3), Section("References", 1, 3, 5))
    return Document(content, "en", blocks, sections, page_labels=("vii", "8"))


EDITS = [
    Edit(Span(1, 6, 9), EditKind.REMOVE, "a citation is not read", "x"),
    Edit(Span(2, 20, 23), EditKind.REPLACE, "a citation is read as its number", "x", "two"),
    Edit(Span(2, 0, 0), EditKind.PAUSE, "a breath", "x"),
    Edit(Span(4, 0, 3), EditKind.REMOVE, "a citation is not read", "x"),
]


def prepared():  # type: ignore[no-untyped-def]
    return prepare_script(two_pages(), JobSettings(), [Fixed("cite", EDITS)])


def test_each_edit_names_its_page_as_numbered_and_as_printed() -> None:
    report = build_report(prepared(), {})
    pages = [(e.where.span, e.where.page, e.where.printed_page) for e in report.edits]
    assert pages == [
        (Span(1, 6, 9), 1, "vii"),
        (Span(2, 0, 0), 1, "vii"),
        (Span(2, 20, 23), 2, "8"),  # the part that holds the span's first character
        (Span(4, 0, 3), 2, "8"),
    ]


def test_each_edit_shows_the_original_and_what_is_said() -> None:
    report = build_report(prepared(), {})
    said = [(e.kind, e.original, e.said, e.spoken) for e in report.edits]
    assert said == [
        (EditKind.REMOVE, "[1]", "", True),
        (EditKind.PAUSE, "", "[pause]", True),
        (EditKind.REPLACE, "[2]", "two", True),
        (EditKind.REMOVE, "[1]", "", False),  # in the reference list, not chosen
    ]


def test_the_json_has_a_fixed_shape() -> None:
    data = report_data(build_report(prepared(), {"language": ""}))
    assert list(data) == [
        "format", "version", "sci2audio", "source", "language", "language_source",
        "language_guess", "settings", "chapters", "counts", "edits", "problems", "not_run",
        "warnings",
    ]  # fmt: skip
    assert (data["format"], data["version"]) == (FORMAT, VERSION) == ("sci2audio-report", 1)
    assert data["source"] == {"name": "two.pdf", "format": "pdf", "sha256": "ab" * 32}
    assert data["chapters"] == [
        {"index": 0, "title": "1 Intro", "blocks": [0, 3], "first_page": 1,
         "references": False, "publisher": False, "selected": True, "utterances": 3},
        {"index": 1, "title": "References", "blocks": [3, 5], "first_page": 2,
         "references": True, "publisher": False, "selected": False, "utterances": 0},
    ]  # fmt: skip
    assert list(data["counts"]) == [str(c) for c in Category]
    assert data["counts"]["citations"] == {
        "label": "Citations", "applied": 3, "not_spoken": 1, "set_aside": 0, "switched_off": 0,
        "kept_short": 0,
    }  # fmt: skip
    assert data["edits"][2] == {
        "category": "citations",
        "step": "cite",
        "kind": "replace",
        "reason": "a citation is read as its number",
        "status": "accepted",
        "spoken": True,
        "original": "[2]",
        "said": "two",
        "chapter": 0,
        "block": 2,
        "start": 20,
        "end": 23,
        "page": 2,
        "printed_page": "8",
    }
    json.dumps(data)  # plain JSON data


def test_the_markdown_names_chapters_counts_and_edits() -> None:
    text = report_markdown(build_report(prepared(), {}))
    assert text.startswith("# What sci2audio will read: two.pdf\n")
    assert "| 2 | References | 2 | no (reference list) | 0 |" in text
    assert "| Citations | 3 | 1 | 0 | 0 |" in text
    assert "## Citations (4)" in text
    assert (
        "- page 2 (printed 8), chapter 1, applied: “\\[2\\]” → read as “two”. "
        "Reason: a citation is read as its number. Step: cite." in text
    )
    assert "chapter 2, not spoken (chapter not chosen): “\\[1\\]” → left out." in text
    assert "(position) → a pause" in text
    assert "## Problems" not in text


def test_the_markdown_escapes_what_markdown_would_read_as_markup() -> None:
    document = two_pages()
    step = Fixed("odd", [Edit(Span(1, 16, 21), EditKind.REMOVE, "odd | text", "x")])
    text = report_markdown(build_report(prepare_script(document, JobSettings(), [step]), {}))
    assert "“\\*odd\\*”" in text
    assert "Reason: odd \\| text." in text


def test_the_script_has_one_utterance_per_line_and_a_blank_line_between_blocks() -> None:
    assert script_text(prepared()) == (
        "sci2audio listening script\nSource: two.pdf\nLanguage: en\n\n"
        "# 1. 1 Intro\n\n1 Intro\n\nFirst and | *odd*.\n\n[pause]\nRuns on to page two two.\n\n"
        "# 2. References (not spoken)\n"
    )


def test_an_empty_chosen_chapter_says_so() -> None:
    step = Fixed(
        "all",
        [
            Edit(Span(3, 0, 10), EditKind.REMOVE, "r", "x"),
            Edit(Span(4, 0, 12), EditKind.REMOVE, "r", "x"),
        ],
    )
    result = prepare_script(two_pages(), JobSettings(chapters=frozenset({1})), [step])
    assert script_text(result).endswith("# 2. References\n\n(nothing to read)\n")
    report = build_report(result, {})
    assert report.chapters[1].utterances == 0


def test_a_line_break_alone_in_an_edit_shows_as_a_return_sign() -> None:
    """#118: an edit of a line-end hyphen holds only a line break (hyphen kept, as in
    "well-known") or a hyphen and a line break (word joined, "welltrained"); its quote shows
    the break instead of looking empty."""
    document = make_document(
        [("paragraph", "a well-known model and a well-\nknown one, well-\ntrained")]
    )
    report = build_report(prepare_script(document, JobSettings(), [LineEndHyphenStep()]), {})
    text = report_markdown(report)
    assert "applied: “↵” → left out." in text
    assert "applied: “-↵” → left out." in text
    assert [edit["original"] for edit in report_data(report)["edits"]] == ["\n", "-\n"]


def test_a_line_break_in_running_text_stays_a_space() -> None:
    assert shown_original("\n") == "↵"
    assert shown_original("-\n") == "-↵"
    assert shown_original(" \n ") == "↵"
    assert shown_original("\u2013\n") == "\u2013↵"  # a range's dash at a line end
    assert shown_original("(Smith et al.,\n2019)") == "(Smith et al., 2019)"
    assert shown_original("a  b") == "a b"
    assert shown_original("") == ""


def test_an_invisible_character_shows_as_its_code_point() -> None:
    """#207: a format character shows nothing, so a quote names it by its code point, in
    running text too; a line break beside one stays "↵"."""
    assert shown_original("\u200b") == "\u27e8U+200B\u27e9"
    assert shown_original("\u00ad\n") == "\u27e8U+00AD\u27e9↵"  # a soft hyphen at a line end
    assert shown_original("Ft\u00adt (1998)") == "Ft\u27e8U+00AD\u27e9t (1998)"
    assert shown_original("\ufeff\u200e") == "\u27e8U+FEFF\u27e9\u27e8U+200E\u27e9"
    assert shown_original("a\u00a0b") == "a b"  # a no-break space is a space, not hidden


def test_a_removed_invisible_character_quotes_visibly_in_the_report() -> None:
    """#207: the unicode clean-up step's removals of a zero-width space and of a soft hyphen
    at a line end quote what they remove; the JSON keeps the text as it is."""
    document = make_document([("paragraph", "ab\u200b text here, a well\u00ad\nknown one.")])
    report = build_report(prepare_script(document, JobSettings(), [UnicodeStep()]), {})
    text = report_markdown(report)
    assert "applied: “⟨U+200B⟩” → left out." in text
    assert "applied: “⟨U+00AD⟩↵” → left out." in text
    assert "“”" not in text
    assert [edit["original"] for edit in report_data(report)["edits"]] == ["\u200b", "\u00ad\n"]


def test_the_report_says_when_plugins_were_switched_off() -> None:
    line = "Text-step plugins: switched off for this job."
    off = build_report(prepared(), {"plugins": False})
    assert line in report_markdown(off)
    assert report_data(off)["settings"]["plugins"] is False
    on = build_report(prepared(), {})
    assert "Text-step plugins" not in report_markdown(on)
    assert "plugins" not in report_data(on)["settings"]


# The one reading of a report's language (#1663). A report sci2audio wrote holds a
# well-formed tag, read as it is; this is the rule the Prepare page read tags by before.
WELL_FORMED = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*$")
TAGS = st.from_regex(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8}){0,3}", fullmatch=True)
NOT_TAGS = (
    st.sampled_from(("", "not a tag", "en_GB", "x", "deutsch", "en-", "-de", " de"))
    | st.text().filter(lambda text: not WELL_FORMED.match(text))
    | st.none()
    | st.integers()
    | st.lists(st.text(), max_size=2)
    | st.dictionaries(st.text(), st.text(), max_size=1)
)
REST = st.dictionaries(
    st.sampled_from(("settings", "language_guess", "language_source")),
    st.none() | st.text() | st.fixed_dictionaries({"language": st.text() | st.none() | TAGS}),
)


@given(TAGS, REST)
def test_a_well_formed_tag_of_a_report_is_read_as_it_is(tag: str, rest: dict) -> None:
    assert report_language({**rest, "language": tag}) == tag


def test_a_report_without_a_tag_is_read_as_a_job_lays_its_document_out() -> None:
    """A job goes by the language setting, else what the file states, else the text's
    guess, else English (`layout.choose_language`). What the file stated is in the tag
    alone, so a report whose tag is no tag tells the rest: the setting it was made with,
    then its guess, then English."""
    guessed = {"language": "de", "words": 40, "german": 30, "english": 0}
    for broken in ({}, {"language": ""}, {"language": None}, {"language": "not a tag"}):
        assert report_language(broken) == "en"
        assert report_language({**broken, "settings": {"language": ""}}) == "en"
        assert report_language({**broken, "settings": {"language": "de-AT"}}) == "de-AT"
        assert report_language({**broken, "language_guess": guessed}) == "de"
        # the setting wins, as in layout
        made = {"settings": {"language": "fr"}, "language_guess": guessed}
        assert report_language({**broken, **made}) == "fr"
        # a guess that told nothing, and a setting or guess that is no tag either
        assert report_language({**broken, "language_guess": {**guessed, "language": ""}}) == "en"
        assert report_language({**broken, "language_guess": {"language": "fr"}}) == "en"
        assert report_language({**broken, "settings": {"language": "x y"}}) == "en"
        assert report_language({**broken, "settings": ["de"], "language_guess": "de"}) == "en"
    assert report_language(None) == "en"


@given(NOT_TAGS, REST)
def test_a_report_always_has_a_language_that_is_a_tag(tag: object, rest: dict) -> None:
    assert WELL_FORMED.match(report_language({**rest, "language": tag}))


def test_a_job_reads_its_documents_language_as_its_report_would_say_it() -> None:
    for tag in ("en", "en-GB", "de", "de-AT", "fr", "deu", "zh-Hans-CN"):
        document = replace(make_document([("paragraph", "Text.")]), language=tag)
        assert document_language(document) == tag
        assert document_language(document) == report_language({"language": tag})
    by_hand = replace(make_document([("paragraph", "Text.")]), language="not a tag")
    assert document_language(by_hand) == "en"


# ---- items skipped silently (#2329, spec #2294 decision 17) ----------------------------------


def with_items() -> Document:
    """A table with its caption, a code block and a formula, prose between them; the second
    chapter holds the formula."""
    return document_with(
        [
            ("heading", "1 Intro"),
            ("paragraph", "The scores follow."),
            Block(BlockKind.CAPTION, "Table 1: Mean scores.", describes=3, label="Table 1"),
            ("table", "Group Mean\nA 1.2"),
            ("code", "print(1)"),
            ("heading", "2 More"),
            ("formula", "E = mc^2"),
            ("paragraph", "It holds."),
        ],
        (Section("1 Intro", 1, 0, 5), Section("2 More", 1, 5, 8)),
    )


KINDS = frozenset({Category.FORMULAS, Category.TABLES_AND_FIGURES, Category.CODE})


def silently(*kinds: Category, **more: Any) -> tuple[ScriptResult, Report]:
    settings = JobSettings(skipped_silently=frozenset(kinds), **more)
    result = prepare_script(with_items(), settings)
    return result, build_report(result, record_form(settings))


def test_a_job_skips_its_kinds_silently_and_reads_the_rest() -> None:
    result, _ = silently(Category.TABLES_AND_FIGURES, Category.CODE)
    assert [u.text for u in result.utterances if not u.pause] == [
        "1 Intro",
        "The scores follow.",
        "Table 1: Mean scores.",
        "2 More",
        "A formula is skipped.",
        "It holds.",
    ]


def test_the_second_run_with_a_models_choices_skips_silently_too() -> None:
    words = "Wir trafen uns wieder (Sommer, 2019) am See."
    document = document_with([("paragraph", words), ("code", "print(1)")], language="de")
    settings = JobSettings(ai=True, skipped_silently=frozenset({Category.CODE}))
    chooser = Chooser(MODEL, MemoryStore(), FakeDecider("b"), 1.0)
    result = prepare_script(document, settings, [CodeNoticeStep(), Brackets()], chooser=chooser)
    said = " ".join(u.text for u in result.utterances)
    assert "(Sommer, 2019)" in said  # the choice was taken, so the steps ran twice
    assert "Codeblock" not in said
    assert "print" not in said


def test_the_json_lists_each_silent_item_as_left_out() -> None:
    _, report = silently(*KINDS)
    data = report_data(report)
    silent = [edit for edit in data["edits"] if edit["status"] == "skipped-silently"]
    assert [(e["category"], e["original"], e["block"], e["chapter"]) for e in silent] == [
        ("formulas", "E = mc^2", 6, 1),
        ("tables-and-figures", "Group Mean\nA 1.2", 3, 0),
        ("code", "print(1)", 4, 0),
    ]
    for edit in silent:
        assert (edit["said"], edit["spoken"], edit["kind"]) == ("", False, "replace")
        assert "Skip silently" in edit["reason"]
        assert "is read instead" not in edit["reason"]  # the notice step's own reason
    assert "is skipped" not in json.dumps(data["edits"])
    assert data["settings"]["skipped_silently"] == ["code", "formulas", "tables-and-figures"]


def test_the_counts_name_silent_items_only_where_there_are_some() -> None:
    _, report = silently(Category.CODE)
    counts = report_data(report)["counts"]
    assert counts["code"] == {
        "label": "Code blocks", "applied": 0, "not_spoken": 0, "set_aside": 0,
        "switched_off": 0, "kept_short": 0, "skipped_silently": 1,
    }  # fmt: skip
    assert [kind for kind, count in counts.items() if "skipped_silently" in count] == ["code"]
    _, plain = silently()
    assert "skipped" not in json.dumps(report_data(plain)["counts"])


def test_the_markdown_reads_a_silent_item_as_left_out() -> None:
    _, report = silently(Category.CODE, chapters=(1,))
    text = report_markdown(report)
    assert (
        "| Category | Applied | Not spoken (chapter not chosen) | Set aside | Switched off "
        "| Kept short | Skipped silently |\n|---|---|---|---|---|---|---|\n" in text
    )
    assert "| Code blocks | 0 | 0 | 0 | 0 | 0 | 1 |" in text
    assert "| Formulas | 1 | 0 | 0 | 0 | 0 | 0 |" in text
    assert (
        "- page 1, chapter 1, skipped silently: “print(1)” → left out. "
        "Reason: no notice is read: Skip silently is chosen for code blocks. "
        "Step: code-notices." in text
    )


def test_a_report_without_a_silent_item_has_no_column_for_them() -> None:
    _, plain = silently()
    chosen = JobSettings(skipped_silently=frozenset({Category.CODE}))
    none = build_report(
        prepare_script(two_pages(), chosen, [Fixed("cite", EDITS)]), record_form(chosen)
    )
    for report in (plain, none):
        assert "Switched off | Kept short |\n" in report_markdown(report)
        assert "ilently" not in report_markdown(report)
