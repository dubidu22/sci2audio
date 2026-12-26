"""What marks a display formula: its printed number, and letters set in a math font (Issue
#21 step 3, PR D2, D-93)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import replace

from sci2audio.core import Block, TextLine, TextRun

# an equation number as printed: "12", "16a", "A.2", "S1", "2.3"
_NUMBER = r"(?:[A-Z]\.?)?\d{1,3}(?:\.\d{1,2})*[a-z]?"
_ALONE = re.compile(rf"\s*\((?P<number>{_NUMBER})\)\s*")
_AT_END = re.compile(rf".*\S\s+\((?P<number>{_NUMBER})\)\s*")
_TAG = re.compile(rf"\\tag\*?\{{\s*(?P<number>{_NUMBER})\s*\}}")  # TeX: \tag{3}

# ---- a formula read from its tags: an EPUB's or a Markdown file's (#2479) ----

MATHS = frozenset({"math", "role:math"})
_DISPLAY = "display:block"  # the reader gives a display formula a line of its own
_HIDDEN = frozenset({"hidden", "aria-hidden"})
_NOTE_REF = frozenset({"role:doc-noteref", "epub:noteref"})
_LIST = frozenset({"li", "dt", "dd"})
_ASIDE_LENGTH = 40  # characters: a line that holds only a number and a stop is short
# as in `extraction.markup`, which may not be imported here: a test runs both over the same lines
_STOP = r"(?:[)\]}\u00bb\u201d\u2019\"']+[.,;:!?\u2026]?|[.,;:!?\u2026])"
_ASIDE = re.compile(rf"\s*(?=\S)(?:{_STOP}\s*)?(?:\((?P<number>{_NUMBER})\)\s*(?:{_STOP}\s*)?)?")


def _beside(stop: str) -> re.Pattern[str]:
    """A line of maths, "\0" for each run, with one number and `stop` beside it."""
    return re.compile(
        rf"\s*(?:\((?P<before>{_NUMBER})\)\s+)?\0+\s*(?:{stop}\s*)?"
        rf"|\s*\0+(?:{stop})?\s+\((?P<after>{_NUMBER})\)\s*(?:{stop}\s*)?"
    )


_BESIDE_DISPLAY = _beside(_STOP)
_BESIDE_MATHS = _beside("[.,;]")  # "n!" and "m:" are read as they stand

_WORD = re.compile(r"[^\W\d_]{2,}")  # two or more letters together
_FAMILY = re.compile(r"[-,]")  # ends a font's family: "XITSMath-Bold", "Cambria,Bold"


def _printed(line: TextLine) -> tuple[list[TextRun], str]:
    """The runs of the line that the file does not hide, and their text, "\0" for each run
    of maths. A note's mark is a word there: "(2)" may be a note's number."""
    runs = [run for run in line.runs if _HIDDEN.isdisjoint(run.tags)]
    pieces = []
    for run in runs:
        if not MATHS.isdisjoint(run.tags):
            pieces.append("\0")
        elif not _NOTE_REF.isdisjoint(run.tags):
            pieces.append("x")
        else:
            pieces.append(run.text.replace("\0", " "))
    return runs, "".join(pieces)


def _in_list(tags: tuple[str, ...]) -> bool:
    """True in an item of a list, but not in a table that stands in one."""
    inside = tags[::-1].index("table") if "table" in tags else len(tags)
    return not _LIST.isdisjoint(tags[len(tags) - inside :])


def display_number(line: TextLine) -> str | None:
    """The number of the formula a line of an EPUB or a Markdown file is, "" for one without;
    None for a line that is no formula. A formula has nothing beside it but one number "(2)"
    and the stop of its sentence. In a list, maths with only a stop is one of its items ("x > 0,")
    and a number before it may be the item's own: both are read, unless the file says that
    the maths is a display formula."""
    if all(MATHS.isdisjoint(run.tags) for run in line.runs):
        return None
    runs, text = _printed(line)
    display = any(_DISPLAY in run.tags for run in runs)
    found = (_BESIDE_DISPLAY if display else _BESIDE_MATHS).fullmatch(text)
    if found is None:
        return None
    if (
        not display
        and not found["after"]
        and text.strip("\0")
        and any(_in_list(run.tags) for run in runs)
    ):
        return None
    beside = found["before"] or found["after"] or ""
    maths = replace(line, runs=tuple(run for run in runs if not MATHS.isdisjoint(run.tags)))
    # the number the maths itself prints
    if any("math" in run.tags for run in maths.runs):
        own = number_in_cell(maths) or _number_in_words(maths) or ""
    else:
        own = number_at_end(maths) or number_tagged(maths) or ""
    if beside and own:
        return None  # a formula takes one number at most
    return beside or own


def aside_number(line: TextLine) -> str | None:
    """The number of a line that holds only a formula's number, its stop or both ("(2)." gives
    "2"), "" for a stop alone; None for any other line."""
    if sum(len(run.text) for run in line.runs) > _ASIDE_LENGTH:
        return None
    found = _ASIDE.fullmatch(_printed(line)[1])
    return None if found is None else found["number"] or ""


def drawable_line(block: Block, lines: Mapping[str, TextLine]) -> str | None:
    """The line whose maths may be drawn for the formula `block`, by its id: its only line, or
    the only one beside lines that hold its number or its stop. None where words stand in the
    block too, or more than one line of maths."""
    if len(block.parts) == 1:
        return block.parts[0].item
    found = [part.item for part in block.parts]
    if not all(item in lines for item in found):
        return None
    maths = [item for item in found if aside_number(lines[item]) is None]
    if len(maths) != 1 or display_number(lines[maths[0]]) is None:
        return None
    return maths[0]


def number_alone(line: TextLine) -> str | None:
    """The equation number a line holds and nothing else ("(16a)" gives "16a")."""
    found = _ALONE.fullmatch(line.text)
    return found["number"] if found else None


def number_at_end(line: TextLine) -> str | None:
    """The equation number that ends a longer line ("a = b (2)" gives "2")."""
    found = _AT_END.fullmatch(line.text)
    return found["number"] if found else None


def number_in_cell(line: TextLine) -> str | None:
    r"""The equation number a formula of an EPUB prints in a table cell of its own, last or
    first: so KaTeX and MathJax write TeX's ``\tag{3}``, with no white space beside it."""
    for run in (line.runs[-1], line.runs[0]) if len(line.runs) > 1 else ():
        if {"math", "mtd", "mtext"} <= set(run.tags) and (found := _ALONE.fullmatch(run.text)):
            return found["number"]
    return None


def _number_in_words(line: TextLine) -> str | None:
    """The equation number that ends a formula of an EPUB in words of its own (<mtext>), after
    white space. A "(2)" of its signs is an operand: the reader writes "x = (2)" with a space."""
    return number_at_end(line) if "mtext" in line.runs[-1].tags else None


def number_tagged(line: TextLine) -> str | None:
    """The equation number a line of TeX gives with ``\\tag{3}`` (the last one), if any."""
    found = list(_TAG.finditer(line.text))
    return found[-1]["number"] if found else None


def is_math_font(name: str, fonts: tuple[str, ...]) -> bool:
    """True if the font sets mathematics, its subset prefix ("ABCDEF+") left out: its name
    starts with one of ``fonts``, its family ends in "Math" ("NewCMMath-Regular",
    "TeXGyreTermesMath-Bold") or its style is "Math" itself ("Asana-Math"). The rule finds
    the unicode-math fonts nobody has listed yet (#2032); "Mathematica-Bold" is no match."""
    name = name.rsplit("+", 1)[-1]
    family, *style = _FAMILY.split(name, maxsplit=1)
    return name.startswith(fonts) or family.endswith("Math") or style == ["Math"]


def math_letters(lines: list[TextLine], fonts: tuple[str, ...]) -> float:
    """The share of the lines' letters set in a math font or that are math symbols."""
    total = maths = 0
    for line in lines:
        for run in line.runs:
            font = is_math_font(run.font, fonts)
            for ch in run.text:
                if ch.isspace():
                    continue
                total += 1
                maths += font or unicodedata.category(ch) == "Sm"
    return maths / total if total else 0.0


def prose(lines: list[TextLine], fonts: tuple[str, ...]) -> bool:
    """True if the lines hold a word of two or more letters set in no math font: running
    text, or an operator's name set in roman ("min"). A display's variables are single
    letters, its digits and brackets may be set in the text's roman (#1954)."""
    return any(
        not is_math_font(run.font, fonts) and _WORD.search(run.text)
        for line in lines
        for run in line.runs
    )
