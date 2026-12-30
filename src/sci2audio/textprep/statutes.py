"""The paragraphs of a German statute cited in the short form (#3088): "§ 280 I 1 BGB" is
"§ 280 Absatz 1 Satz 1 BGB", as lawyers say it."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.notation import Candidate, roman_value

_PART = (
    r"(?:[IVX]{1,5}|\d{1,4}[a-z]?|und|(?:S|Nr|Alt|Var|Hs)\.\s\d{1,3}"
    r"|(?:Satz|Absatz|Nummer|Alternative|Variante|Halbsatz)\s\d{1,3})(?!\w)"
)
_PARTS = rf"(?P<parts>\s\d{{1,4}}[a-z]?(?:,?\s{_PART}){{1,24}})"
_CITED = re.compile(
    rf"(?:§|(?<!\w)Paragrafen){_PARTS}"
    # "Art. 2 I" may be a part of any text, before the short name of a law it is a citation
    rf"|(?<!\w)Art(?:\.|ikeln?){_PARTS.replace('parts', 'article')}"
    r"(?=\s(?:i\.\s?V\.\s?m\.|des\s|Grundgesetz|(?![IVX]+(?!\w))[A-ZÄÖÜ][A-Za-zÄÖÜäöü]{0,8}[A-ZÄÖÜ](?!\w)))"
)
_PARAGRAPH = re.compile(
    r"(?<=\s)(?P<roman>[IVX]{1,5})(?!\w)"
    # "I 1" but not "I 1. Alt."
    r"(?P<sentence>\s(?=\d{1,2}(?!\w|\.\s(?:Alt|Var|Hs|Fall|Halbsatz))))?"
)


def paragraphs_of_a_statute(text: str) -> Iterator[Candidate]:
    """Each Roman numeral after a section's number, and the sentence's number after it."""
    for cited in _CITED.finditer(text):
        group = "parts" if cited["parts"] else "article"
        for match in _PARAGRAPH.finditer(text, *cited.span(group)):
            number = roman_value(match["roman"])
            if not number:
                continue
            words = f"Absatz {number}{' Satz ' if match['sentence'] else ''}"
            yield Candidate(*match.span(), words, f'"{match[0]}" read as "{words}"')
