"""Every word the text steps add to the script, in one table per language (Q3, D-145).

The steps of #64 add short notices where something is not read ("Table 2 is skipped.") and
introduce each footnote ("Footnote 1."); the citations step of #66 reads a numeric citation
the sentence needs as "reference 12" (D-172). Their wording lives here, and only here, so a
language added later adds one row and changes no step. v1.0 read English notices only (D-50,
Q10); from v1.1 on a job's notices are in its language, English or German (D-456, #212).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from sci2audio.core import BlockKind

_GLUED = re.compile(r"([^\W\d_]+\.)(\S+)")  # "Fig.3": a short word, then its number


@dataclass(frozen=True)
class Wording:
    """The words of the notices and footnote introductions in one language."""

    skipped_one: str  # "{} is skipped."
    skipped_many: str  # "{} are skipped."
    list_comma: str  # ", " between names of a list
    list_and: str  # " and " before the last name
    unnamed: Mapping[BlockKind, str]  # a placeholder that nothing names
    formula: str  # "Formula {}": a formula named by its printed number
    footnote: str  # "Footnote {}.": a note introduced by its number or letter
    footnote_unnamed: str  # "Footnote.": a note with a symbol mark or none
    reference: str  # "reference 12": a numeric citation the sentence needs (D-172)
    references: str  # "references 3 and 5"
    range_to: str  # "references 2 to 6"
    shows: str  # "It shows: {}": a figure's alt text after its notice (#191)
    # label words printed in short, read in full: "Fig. 3" is read "Figure 3"
    label_words: Mapping[str, str] = field(default_factory=dict)

    def skipped(self, names: Sequence[str], kind: BlockKind) -> str:
        """The notice for a placeholder with these names, or the unnamed one."""
        if not names:
            return self.unnamed[kind]
        if len(names) == 1:
            return self.skipped_one.format(names[0])
        listed = self.list_comma.join(names[:-1]) + self.list_and + names[-1]
        return self.skipped_many.format(listed)

    def label(self, printed: str) -> str:
        """A caption label as it is read: its first word in full if it is printed short.

        The word is looked up in any case ("FIG. 3" is read "Figure 3"), and a short word
        printed against its number is split from it ("Fig.3" is read "Figure 3").
        """
        words = {short.casefold(): full for short, full in self.label_words.items()}
        word, space, rest = printed.partition(" ")
        if not space and (glued := _GLUED.match(word)) and glued[1].casefold() in words:
            word, space, rest = glued[1], " ", glued[2]
        return words.get(word.casefold(), word) + space + rest


ENGLISH = Wording(
    skipped_one="{} is skipped.",
    skipped_many="{} are skipped.",
    list_comma=", ",
    list_and=" and ",
    unnamed={
        BlockKind.TABLE: "A table is skipped.",
        BlockKind.FIGURE: "A figure is skipped.",
        BlockKind.FORMULA: "A formula is skipped.",
        BlockKind.CODE: "A code block is skipped.",  # D-545
    },
    formula="Formula {}",
    footnote="Footnote {}.",
    footnote_unnamed="Footnote.",
    reference="reference",
    references="references",
    range_to="to",
    shows="It shows: {}",
    label_words={
        "Fig.": "Figure",
        "Figs.": "Figures",
        "Tab.": "Table",
        "Tabs.": "Tables",
        "Eq.": "Equation",
        "Eqs.": "Equations",
        "Alg.": "Algorithm",
    },
)

# German (#212, D-517 to D-520): "Formel 4 wird übersprungen.", "Fußnote 1."; espeak-ng German
# reads "Fußnote 1." as a count ("eins"), not an ordinal. The reference words are #101's.
GERMAN = Wording(
    skipped_one="{} wird übersprungen.",
    skipped_many="{} werden übersprungen.",
    list_comma=", ",
    list_and=" und ",
    unnamed={
        BlockKind.TABLE: "Eine Tabelle wird übersprungen.",
        BlockKind.FIGURE: "Eine Abbildung wird übersprungen.",
        BlockKind.FORMULA: "Eine Formel wird übersprungen.",
        BlockKind.CODE: "Ein Codeblock wird übersprungen.",  # espeak-ng: a long "o"
    },
    formula="Formel {}",
    footnote="Fußnote {}.",
    footnote_unnamed="Fußnote.",
    reference="Quelle",
    references="Quellen",
    range_to="bis",
    shows="Sie zeigt: {}",
    # the readings of the German abbreviation table (#113) for the same short labels
    label_words={
        "Abb.": "Abbildung",
        "Tab.": "Tabelle",
        "Gl.": "Gleichung",
        "Alg.": "Algorithmus",
    },
)

WORDING: Mapping[str, Wording] = {"en": ENGLISH, "de": GERMAN}  # by primary language tag


def wording_for(language: str) -> Wording:
    """The wording for a job's language ("en-GB" uses "en"); English where none exists."""
    return WORDING.get(language.split("-", 1)[0].lower(), ENGLISH)


# The job's own footnote hint (#2332, spec decision 18): one line of the user's words with at
# most one placeholder for the note's mark. It is checked here once, for the app, the API and
# the settings file alike, and never handed to `str.format` as typed.
FOOTNOTE_NUMBER = "{number}"
FOOTNOTE_HINT_MAX = 80  # characters: a hint is a few words before every note
# what may follow an opening placeholder and goes with it when the note has no number
_AFTER_OPENING = re.compile(r"\A[.:,;)\]]*\s*")


def footnote_hint_problem(hint: str) -> str | None:
    """What is wrong with a footnote hint, in words a person can act on; None if nothing.

    An empty hint is no problem: it speaks no hint (#2333)."""
    if not hint:
        return None
    if "".join(hint.splitlines()) != hint:
        return "The footnote hint must be one line."
    if any(unicodedata.category(character) in ("Cc", "Cs") for character in hint):
        # no voice says one, and half a surrogate pair can't be written to a file (#2334)
        return "The footnote hint may hold no control characters, such as a tab."
    if len(hint) > FOOTNOTE_HINT_MAX:
        return f"The footnote hint is {len(hint)} characters long; at most {FOOTNOTE_HINT_MAX} fit."
    if hint.count(FOOTNOTE_NUMBER) > 1:
        return f"The footnote hint may hold {FOOTNOTE_NUMBER} once only."
    rest = hint.replace(FOOTNOTE_NUMBER, "")
    if "{" in rest or "}" in rest:
        return f"The footnote hint may hold no braces but those of {FOOTNOTE_NUMBER}."
    if not any(character.isalpha() for character in rest):
        # a number alone reads as the note's own text, and a symbol mark would say nothing
        return f"The footnote hint needs a word besides {FOOTNOTE_NUMBER}, such as Note."
    return None


def with_footnote_hint(wording: Wording, hint: str | None) -> Wording:
    """The wording with a note introduced in the hint's words; unchanged for None or "".

    `footnote` is the hint as a format string for the mark, the user's own braces escaped;
    `footnote_unnamed`, for a note whose mark no voice reads, drops the placeholder with the
    white space before it ("Note {number}:" gives "Note:"), or, where the hint opens with
    it, with the punctuation and white space after it ("{number}. Note" gives "Note")."""
    if not hint or not hint.strip():
        return wording  # an empty hint is #2333's
    hint = hint.strip()
    escaped = hint.replace("{", "{{").replace("}", "}}")
    named = escaped.replace(FOOTNOTE_NUMBER.replace("{", "{{").replace("}", "}}"), "{}")
    before, number, after = hint.partition(FOOTNOTE_NUMBER)
    if not number:
        unnamed = hint
    elif before.strip():
        unnamed = before.rstrip() + after
    else:
        unnamed = after[_AFTER_OPENING.match(after).end() :]  # type: ignore[union-attr]
    return replace(wording, footnote=named, footnote_unnamed=unnamed)


def default_footnote_hint(language: str) -> str:
    """The language's own footnote hint as a person would type it ("Footnote {number}.")."""
    return wording_for(language).footnote.replace("{}", FOOTNOTE_NUMBER)


def footnote_word(hint: str | None, language: str) -> str | None:
    """The word a note's number follows in its hint ("Fußnote" in "Fußnote 1."), or None
    where the hint sets no word right before it."""
    pattern = with_footnote_hint(wording_for(language), hint).footnote
    word = _WORD_BEFORE_NUMBER.search(pattern.partition("{}")[0])
    return word["word"] if word and "{}" in pattern else None


_WORD_BEFORE_NUMBER = re.compile(r"(?P<word>[^\W\d_]+)\s+\Z")
