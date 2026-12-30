"""The note boxes and task lists of Markdown, read from the file to the spoken text (#3033)."""

from __future__ import annotations

import pytest

from sci2audio.core import BlockKind
from sci2audio.extraction import read_markdown
from sci2audio.layout import build_document
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text


def _both_runs(markdown: str, language: str) -> str:
    document = build_document(read_markdown(markdown.encode(), "notes.md"))
    first = run_steps(document, StepContext(language), strict=True)
    again = rebuilt_from_script(document, first.script())
    second = run_steps(again, StepContext(language), strict=True)
    assert spoken_text(second.script()) == spoken_text(first.script())
    return spoken_text(first.script())


@pytest.mark.parametrize(
    ("markdown", "language", "said"),
    [
        ("> [!NOTE]\n> The API is new.", "en", "Note: The API is new."),
        ("> [!IMPORTANT]\n> Read this.", "en", "Important: Read this."),
        ("> [!warning]- Old files\n> They go.", "en", "Warning: Old files They go."),
        ("> [!TIP]\n> Das geht schneller.", "de", "Tipp: Das geht schneller."),
        ("> [!CAUTION]\n> Das löscht alles.", "de", "Vorsicht: Das löscht alles."),
        ("- [x] tested\n- [ ] released", "en", "Done: tested To do: released"),
        ("1. [X] geprüft\n2. [ ] gedruckt", "de", "Erledigt: geprüft Offen: gedruckt"),
    ],
)
def test_a_drawn_box_is_read_in_words(markdown: str, language: str, said: str) -> None:
    assert _both_runs(markdown, language).strip() == said


@pytest.mark.parametrize(
    "markdown",
    [
        "[x] is the integer part of x.",  # no list, so no box
        "> [!custom]\n> A box of the author's own name.",
        "The sign [!NOTE] stands in the text.",
        "- [y] is no box",
    ],
)
def test_what_is_no_box_stays_as_printed(markdown: str) -> None:
    said = _both_runs(markdown, "en")
    assert said.strip() == " ".join(markdown.replace("> ", "").removeprefix("- ").split())


def test_a_list_of_another_kind_of_document_has_no_task_boxes() -> None:
    document = make_document([(BlockKind.LIST_ITEM, "[x] is the integer part of x")], "en")
    run = run_steps(document, StepContext("en"), strict=True)
    assert spoken_text(run.script()).strip() == "[x] is the integer part of x"
