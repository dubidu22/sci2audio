"""A display formula of a Markdown file, wherever its `$$` stand (#2479, part 4, decisions 15
and 16): under a line of text, in a list or a quotation, inside a sentence."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from linear_time import assert_linear

from sci2audio.core import BlockKind, Document
from sci2audio.extraction import extract_markdown_formulas, read_markdown
from sci2audio.layout import build_document, drawable_line
from sci2audio.textprep import StepContext, run_steps, spoken_text

pytestmark = pytest.mark.timeout(60)

FORMULA = BlockKind.FORMULA
HAVE = "paragraph: We have"
AB = ("", "a = b")


def laid_out(text: str) -> Document:
    return build_document(read_markdown(text.encode(), "notes.md"))


def shape(text: str) -> list[str | tuple[str, str]]:
    """Each block: its text, but for a formula its number and its text."""
    return [
        (block.label, block.text.replace("\n", " "))
        if block.kind is FORMULA
        else f"{block.kind}: {block.text}".replace("\n", " ")
        for block in laid_out(text).blocks
    ]


def spoken(text: str, language: str) -> str:
    return spoken_text(run_steps(laid_out(text), StepContext(language), strict=True).script())


def test_what_a_listener_hears() -> None:
    text = "We have\n$$\nE = mc^2\n$$\nwhere m is mass, and $$a = b$$, so $$c = d$$ (2)."
    assert spoken(text, "en") == (
        "We have A formula is skipped. where m is mass, and A formula is skipped. so "
        "Formula 2 is skipped."
    )
    german = spoken(text, "de")
    assert "$" not in german
    assert german.count("wird übersprungen.") == 3


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # directly under a line of text, and with one directly under it
        ("We have\n$$\na = b\n$$\nwhere.", [HAVE, AB, "paragraph: where."]),
        ("We have\n$$a = b$$\nwhere.", [HAVE, AB, "paragraph: where."]),
        ("We have\n$$a = b$$ (2)\nso.", [HAVE, ("2", "a = b (2)"), "paragraph: so."]),
        # lines that would start a list, a heading's line or a rule
        ("We have\n$$\na\n+ b\n= c\n$$\nso.", [HAVE, ("", "a + b = c"), "paragraph: so."]),
        ("We have\n$$\na\n- b\n---\nc\n$$", [HAVE, ("", "a - b --- c")]),
        # in a list and in a quotation
        (
            "- We have\n  $$\n  a = b\n  $$\n  so.",
            ["list_item: We have", AB, "list_item: so."],
        ),
        ("- We have $$a = b$$ so.", ["list_item: We have", AB, "list_item: so."]),
        ("> We have\n> $$a = b$$\n> so.", [HAVE, AB, "paragraph: so."]),
        ("> We have\n$$a = b$$", [HAVE, AB]),
        # inside a sentence, with its stop
        ("We have $$a = b$$ so.", [HAVE, AB, "paragraph: so."]),
        ("We have $$a = b$$, so.", [HAVE, ("", "a = b ,"), "paragraph: so."]),
        ("We have\n\n$$a = b$$.\n\nSo.", [HAVE, ("", "a = b ."), "paragraph: So."]),
        ("We have\n$$a = b$$.", [HAVE, ("", "a = b .")]),
        ("We have $$a = b$$ (2).", [HAVE, ("2", "a = b (2).")]),
        ("*We have $$a = b$$ so.*", [HAVE, AB, "paragraph: so."]),
        # what keeps its line
        ("# The $$x$$ law\n\nSo.", ["heading: The x law", "paragraph: So."]),
        ("| a | b |\n|---|---|\n| $$x$$ | so |", ["table: a b x so"]),
        # no maths
        ("We have\n\n    $$a = b$$", [HAVE, "code: $$a = b$$"]),
        ("We have\n$$\nno end\n\nSo $$.", ["paragraph: We have $$ no end", "paragraph: So $$."]),
        ("We have `$$a$$` so.", ["paragraph: We have $$a$$ so."]),
    ],
)
def test_a_formula_is_a_block_of_its_own(text: str, expected: list[str | tuple[str, str]]) -> None:
    assert shape(text) == expected


@pytest.mark.parametrize(
    ("text", "tex"),
    [
        ("We have\n$$\na\n+ b\n$$\nso.", ["a\n+ b"]),
        ("> We have\n> $$\n> a\n> + b\n> $$", ["a\n+ b"]),
        ("We have $$a = b$$, where $$c$$ (2).", ["a = b", "c"]),
        ("We have $$a\n= b$$.", ["a\n= b"]),
    ],
)
def test_the_page_draws_it(text: str, tex: list[str], tmp_path: Path) -> None:
    path = tmp_path / "notes.md"
    path.write_text(text, encoding="utf-8", newline="")
    document = build_document(read_markdown(path.read_bytes(), path.name))
    lines = {line.id: line for page in document.content.pages for line in page.lines}
    found = extract_markdown_formulas(path, hashlib.sha256(path.read_bytes()).hexdigest())
    assert found is not None
    drawn = [drawable_line(block, lines) for block in document.blocks if block.kind is FORMULA]
    assert [found[lines[item].text] for item in drawn if item is not None] == tex


PIECES = st.lists(
    st.sampled_from(
        [
            *("@", "@\n", "\n", "\n\n", " ", "$$", "$$a = b$$", "\n$$\n", "$", "$a$"),
            *(".", ", ", " (2)", "\n- ", "\n> ", "\n## ", "    ", "`", "*", "5", "+ b\n"),
        ]
    ),
    max_size=14,
)


@given(PIECES)
@example(["@", "\n$$\n", "@", "\n\n", "@", "\n$$\n"])
def test_no_word_is_lost_or_read_twice(pieces: list[str]) -> None:
    # three backticks open a code block, and a word after them names its language
    parts = re.sub("`{3,}", "``", "".join(pieces)).split("@")
    words = [f"w{n}w" for n in range(len(parts) - 1)]
    text = "So.\n\n" + "".join(p + w for p, w in zip(parts, [*words, ""], strict=True))
    found = [w for block in laid_out(text).blocks for w in re.findall(r"w\d+w", block.text)]
    assert sorted(found) == sorted(words)


@pytest.mark.parametrize("opening", ["$$a\n", "$$a b $$ c\n", "$$\n", "Text $$a", "> $$a\n"])
def test_dollars_without_an_end_are_read_in_linear_time(opening: str) -> None:
    """The plugin's rule searches to the end of the block from every line that opens one."""
    assert_linear(
        lambda text: read_markdown(text.encode(), "a.md"), lambda n: "Text\n" + opening * n, 5_000
    )
