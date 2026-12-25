"""What marks a display formula: its printed number, and letters set in a math font (Issue
#21 step 3, PR D2, D-93)."""

from __future__ import annotations

import re
import unicodedata

from sci2audio.core import TextLine

# an equation number as printed: "12", "16a", "A.2", "S1", "2.3"
_NUMBER = r"(?:[A-Z]\.?)?\d{1,3}(?:\.\d{1,2})*[a-z]?"
_ALONE = re.compile(rf"\s*\((?P<number>{_NUMBER})\)\s*")
_AT_END = re.compile(rf".*\S\s+\((?P<number>{_NUMBER})\)\s*")
_TAG = re.compile(rf"\\tag\*?\{{\s*(?P<number>{_NUMBER})\s*\}}")  # TeX: \tag{3}
_WORD = re.compile(r"[^\W\d_]{2,}")  # two or more letters together
_FAMILY = re.compile(r"[-,]")  # ends a font's family: "XITSMath-Bold", "Cambria,Bold"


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
