"""`markdown_data_pictures` gives the `data:` address of each picture that has one, by the
id `read_markdown` gives that picture (#1121); what `read_markdown` records does not change."""

from __future__ import annotations

import pytest

from sci2audio.extraction import markdown_data_pictures, read_markdown

pytestmark = pytest.mark.timeout(60)

A = "data:image/png;base64,AAAA"
B = "data:image/jpeg;base64,BBBB"


def test_each_data_picture_is_named_by_its_pictures_id() -> None:
    text = (
        f"# One\n\n![Beside](chart.png)\n\n![First]({A})\n\n"
        f'<p><img alt="Second" src="{B}"> and <img alt="None"></p>\n\n'
        f"```\n![Code]({A})\n```\n\n![Third][a]\n\n[a]: {A}\n"
    ).encode()
    content = read_markdown(text, "notes.md")
    (page,) = content.pages
    assert [(p.id, p.alt, p.ref) for p in page.pictures] == [
        ("p1-i1", "Beside", "chart.png"),
        ("p1-i2", "First", ""),
        ("p1-i3", "Second", ""),
        ("p1-i4", "None", ""),
        ("p1-i5", "Third", ""),
    ]
    assert markdown_data_pictures(text, "notes.md") == {"p1-i2": A, "p1-i3": B, "p1-i5": A}


def test_a_file_without_data_pictures_has_none() -> None:
    assert markdown_data_pictures(b"# One\n\n![Beside](chart.png)\n", "notes.md") == {}
