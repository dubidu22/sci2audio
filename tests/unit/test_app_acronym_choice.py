"""The script job chooses how often a term the paper defines is said in full (#346, #1703):
the full term the first n times per chapter or audiobook, the short form after that, as the
job's settings say; the report and the check table say why a use was kept short."""

from __future__ import annotations

from app_helpers import document_with

from sci2audio.app import JobSettings, build_report, prepare_script, report_data, report_markdown
from sci2audio.app.chunks import chunk_key
from sci2audio.app.job import settings_data
from sci2audio.core import Document, Section
from sci2audio.textprep import Category, Status
from sci2audio.web import pages
from sci2audio.web.i18n import strings

P, H = "paragraph", "heading"


def paper() -> Document:
    blocks = [
        (P, "A Title"),
        (H, "1 Intro"),
        (P, "We train a Multi-Layer Perceptron (MLP). The MLP has two layers."),
        (H, "2 More"),
        (P, "The MLP works. The MLP stops."),
    ]
    sections = (Section("1 Intro", 1, 1, 3), Section("2 More", 1, 3, 5))
    return document_with(blocks, sections, title="A Title")


def said(settings: JobSettings) -> list[str]:
    return [u.text for u in prepare_script(paper(), settings).utterances]


def test_by_default_the_full_term_is_said_once_per_chapter() -> None:
    assert said(JobSettings()) == [
        "A Title",
        "1 Intro",
        "We train a Multi-Layer Perceptron, abbreviated as MLP.",
        "The MLP has two layers.",
        "2 More",
        "The Multi-Layer Perceptron works.",
        "The MLP stops.",
    ]


def test_the_settings_choose_how_often_and_where_it_is_counted() -> None:
    assert said(JobSettings(acronym_full_uses=2))[3:] == [
        "The Multi-Layer Perceptron has two layers.",
        "2 More",
        "The Multi-Layer Perceptron works.",
        "The Multi-Layer Perceptron stops.",
    ]
    assert said(JobSettings(acronym_scope="audiobook"))[5:] == [
        "The MLP works.",
        "The MLP stops.",
    ]


def test_the_audiobook_is_counted_in_the_order_the_chapters_are_read() -> None:
    settings = JobSettings(chapters=(2, 1), acronym_scope="audiobook")
    assert said(settings) == [
        "2 More",
        "The Multi-Layer Perceptron works.",
        "The MLP stops.",
        "1 Intro",
        "We train a Multi-Layer Perceptron, abbreviated as MLP.",
        "The MLP has two layers.",
    ]


def keys(settings: JobSettings) -> list[str]:
    return [
        chunk_key(text, "af_heart", 1.0, "kokoro", "1.0", letter_speed=settings.letter_speed)
        for text in said(settings)
    ]


def test_the_same_settings_give_the_same_chunk_keys_and_n_moves_only_a_term_s_utterances() -> None:
    assert keys(JobSettings()) == keys(JobSettings())
    one, two = said(JobSettings()), said(JobSettings(acronym_full_uses=2))
    assert len(one) == len(two)
    changed = [(a, b) for a, b in zip(one, two, strict=True) if a != b]
    assert changed
    for before, after in changed:
        assert "MLP" in before
        assert "Multi-Layer Perceptron" in after
    unchanged = {a for a, b in zip(one, two, strict=True) if a == b}
    assert {k for k, t in zip(keys(JobSettings()), one, strict=True) if t in unchanged} <= set(
        keys(JobSettings(acronym_full_uses=2))
    )


def test_a_use_kept_short_is_reported_with_its_reason() -> None:
    result = prepare_script(paper(), JobSettings())
    report = build_report(result, settings_data(JobSettings()))
    kept = [edit for edit in report.edits if edit.status is Status.KEPT_SHORT]
    assert [(e.original, e.said, e.spoken, e.chapter) for e in kept] == [
        ("MLP", "MLP", False, 1),
        ("MLP", "MLP", False, 2),
    ]
    assert kept[0].reason == "said as MLP: heard in full earlier in this chapter"
    count = next(c for c in report.counts if c.category is Category.ACRONYMS)
    assert (count.applied, count.kept_short) == (2, 2)
    data = report_data(report)
    assert data["counts"]["acronyms"]["kept_short"] == 2
    assert data["counts"]["citations"]["kept_short"] == 0
    row = next(e for e in data["edits"] if e["status"] == "kept-short")
    assert (row["said"], row["reason"]) == ("MLP", kept[0].reason)
    assert row["kept_short"] == "chapter"
    text = report_markdown(report)
    assert "| Acronyms | 2 | 0 | 0 | 0 | 2 |" in text
    assert (
        "chapter 2, kept short: “MLP” → read as “MLP”. "
        "Reason: said as MLP: heard in full earlier in this chapter. Step: acronyms." in text
    )


def test_the_reason_names_the_audiobook_when_it_is_counted_there() -> None:
    settings = JobSettings(acronym_scope="audiobook")
    report = build_report(prepare_script(paper(), settings), settings_data(settings))
    kept = [edit for edit in report.edits if edit.status is Status.KEPT_SHORT]
    assert {e.reason for e in kept} == {"said as MLP: heard in full earlier in this audiobook"}


def test_the_check_table_says_why_a_use_is_kept_short_in_english_and_german() -> None:
    for scope, english, german in [
        (
            "chapter",
            "said as printed: heard in full earlier in this chapter",
            "wie gedruckt gelesen: vorher in diesem Kapitel ausgeschrieben gehört",
        ),
        (
            "audiobook",
            "said as printed: heard in full earlier in this audiobook",
            "wie gedruckt gelesen: vorher in diesem Hörbuch ausgeschrieben gehört",
        ),
    ]:
        edit = {"status": "kept-short", "spoken": False, "kept_short": scope}
        assert pages._status(edit, strings("en")) == english
        assert pages._status(edit, strings("de")) == german
    counts = {"applied": 2, "kept_short": 3}
    assert pages._counts(counts, strings("en")) == "2 heard, 3 said as printed"
    assert pages._counts(counts, strings("de")) == "2 hörbar, 3 wie gedruckt gelesen"
