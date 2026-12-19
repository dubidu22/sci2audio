"""A Markdown file's TeX formulas, read again for the page to draw them (#2475, part of #2343).

`extract_markdown_formulas` parses the file once more and gives, for each `$$` block, its TeX
as typed (line ends kept, the label after it apart) under the text that block has in the
record. A text two different formulas share is left out, and so is one that a line of other
maths in the file also has: a formula is never drawn from another one's TeX.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from sci2audio.core import BlockKind
from sci2audio.extraction import extract_markdown_formulas, read_markdown
from sci2audio.layout import build_document

pytestmark = pytest.mark.timeout(60)


def formulas(tmp_path: Path, text: str) -> dict[str, str] | None:
    path = tmp_path / "notes.md"
    path.write_text(text, encoding="utf-8", newline="")
    return extract_markdown_formulas(path, hashlib.sha256(path.read_bytes()).hexdigest())


def formula_texts(text: str) -> list[str]:
    """The text of each FORMULA block the record of `text` holds."""
    document = build_document(read_markdown(text.encode(), "notes.md"))
    return [block.text for block in document.blocks if block.kind is BlockKind.FORMULA]


def test_a_display_formula_gives_its_tex_under_its_text_in_the_record(tmp_path: Path) -> None:
    text = (
        "Text.\n\n$$ a = b $$\n\nMore.\n\n$$ c = d $$ (2)\n\nMore.\n\n$$ e = f $$ (eq-mass)\n\n"
        "And\n\n$$ f = SU (2) $$\n"
    )
    found = formulas(tmp_path, text)
    assert found == {
        "a = b": "a = b",
        "c = d (2)": "c = d",
        "e = f (eq-mass)": "e = f",
        "f = SU (2)": "f = SU (2)",
    }
    assert set(formula_texts(text)) <= set(found)  # each is found under its record's text


def test_a_text_two_different_formulas_share_gives_none(tmp_path: Path) -> None:
    found = formulas(tmp_path, "$$ g = h $$ (2)\n\nText.\n\n$$ g = h (2) $$\n\n$$ x $$\n")
    assert found == {"x": "x"}
    # the same formula twice is one TeX: it is kept
    assert formulas(tmp_path, "$$ y = 1 $$\n\nText.\n\n$$ y = 1 $$\n") == {"y = 1": "y = 1"}


def test_a_formula_in_a_list_or_a_quotation_gives_its_tex(tmp_path: Path) -> None:
    text = "- item\n\n  $$ y = 1 $$\n\n> $$ z = 2 $$\n"
    assert formulas(tmp_path, text) == {"y = 1": "y = 1", "z = 2": "z = 2"}
    assert formula_texts(text) == ["y = 1", "z = 2"]


def test_line_ends_in_the_tex_come_back_as_typed(tmp_path: Path) -> None:
    text = (
        "$$\na = b % note\n+ c\n$$\n\n"
        "$$\n\\begin{aligned}\nx &= 1 \\\\\ny &= 2\n\\end{aligned}\n$$\n"
    )
    found = formulas(tmp_path, text)
    assert found == {
        "a = b % note + c": "a = b % note\n+ c",
        "\\begin{aligned} x &= 1 \\\\ y &= 2 \\end{aligned}": (
            "\\begin{aligned}\nx &= 1 \\\\\ny &= 2\n\\end{aligned}"
        ),
    }
    assert set(formula_texts(text)) == set(found)


def test_markup_characters_come_back_as_typed(tmp_path: Path) -> None:
    found = formulas(tmp_path, '$$ a < b & \\text{"c"} $$\n')
    assert found == {'a < b & \\text{"c"}': 'a < b & \\text{"c"}'}


def test_other_maths_gives_none(tmp_path: Path) -> None:
    text = (
        "Inline $a = b$ maths.\n\n```\n$$ c = d $$\n```\n\n"
        "<math><mi>e</mi></math>\n\n"
        '<div role="math">f = g</div>\n\n'
        "    $$ h = i $$\n"
    )
    assert formulas(tmp_path, text) == {}


def test_a_formula_whose_text_other_maths_also_has_gives_none(tmp_path: Path) -> None:
    # a role="math" element typed into the file reads as the same line as the $$ block: the
    # line cannot tell which is which, so neither is drawn
    text = '$$ f = g $$\n\n<div role="math">f = g</div>\n\n$$ k $$\n'
    assert formulas(tmp_path, text) == {"k": "k"}


def test_a_file_that_differs_or_is_gone_gives_none(tmp_path: Path) -> None:
    path = tmp_path / "notes.md"
    path.write_text("$$ a = b $$\n", encoding="utf-8")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert extract_markdown_formulas(path, digest) == {"a = b": "a = b"}
    assert extract_markdown_formulas(path, "0" * 64) is None
    path.unlink()
    assert extract_markdown_formulas(path, digest) is None


def test_a_file_that_cannot_be_read_gives_none(tmp_path: Path) -> None:
    path = tmp_path / "notes.md"
    path.write_bytes(b"  \n\n")  # no text: the reader fails
    assert extract_markdown_formulas(path, hashlib.sha256(path.read_bytes()).hexdigest()) is None
