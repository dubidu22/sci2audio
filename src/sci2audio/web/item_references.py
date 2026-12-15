# ruff: noqa: RUF001  (dashes and quotes are meant as papers print them)
"""Where the text refers to a figure, table, algorithm, listing or formula it shows (#2472,
#2338, spec #2294 decision 9): "as Figure 3 shows", "Tables 2 and 3", "nach Gl. (4)", and an
EPUB link to an item. The Listen page brings such an item back to the top of the figures
pane; nothing spoken changes, and nothing here is written to a file.

A reference is a label word and a number, in English or German whatever the document's
language, as a caption or a formula prints its label; a formula's number alone in brackets
counts only after a cue word ("by (1)"). Another work's item ("Figure 3 of [12]") and a
supplement's ("Supplementary Fig. 3"), whose numbers start anew, are none. The patterns hold
no nested repeats, as the text comes from the user's file.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from sci2audio.core import Block, BlockKind, Document, TextLine

# the label words, lower case, by the kind of item they name; a short form needs its full
# stop, except "Fig" and "Figs", which papers print without one ("Fig 1")
_FULL = {
    "figure": "figure figures abbildung abbildungen",
    "table": "table tables tabelle tabellen",
    "algorithm": "algorithm algorithms algorithmus algorithmen",
    "listing": "listing listings quelltext quelltexte",
    "formula": "equation equations formula formulas formulae gleichung gleichungen formel formeln",
}
_SHORT = {
    "figure": "fig. figs. abb. fig figs",
    "table": "tab. tabs.",
    "algorithm": "alg. algs.",
    "formula": "eq. eqs. eqn. eqns. gl. gln.",
}
_KIND = {
    word: kind
    for table in (_FULL, _SHORT)
    for kind, words in table.items()
    for word in words.split()
}
# after these a comma goes on with the list ("Figures 2, 3 and 5"); after a singular word it
# ends it ("In Table 2, 14 systems"), unless the numbers stand in brackets
_PLURAL = frozenset(
    {
        *("figures", "figs", "figs.", "abbildungen", "tables", "tabs.", "tabellen"),
        *("algorithms", "algs.", "algorithmen", "listings", "quelltexte", "equations", "eqs."),
        *("eqns.", "formulas", "formulae", "gleichungen", "gln.", "formeln"),
    }
)
# a word cut at a line end ("Ta-\nble"), also with a soft hyphen, may break between any two
# of its letters
_BREAK = r"(?:[-­] ?\n ?|­)?"


def _word(word: str) -> str:
    letters = word.removesuffix(".")
    pattern = _BREAK.join(re.escape(letter) for letter in letters)
    return pattern + r"\." if word.endswith(".") else pattern


_WORDS = "|".join(_word(word) for word in sorted(_KIND, key=len, reverse=True))
# a label's number as layout finds it ("3", "3.2", "A1", "A.3"); a formula's may end in a
# letter ("16a")
_NUMBER = r"(?:[A-Z]\.?)?\d{1,3}(?:\.\d{1,2})*"
_ENDS = r"(?![^\W_])"  # no letter or digit goes on
# a figure's parts after its number: "3a-c", "3a,b", "3(b)"
_PARTS = r"(?:(?:\s?[-–,]\s?[a-z](?![^\W_]))+|\s?\([a-z](?:\s?[-–,]\s?[a-z])*\))?"
# one number: in brackets, plain with its parts, or Roman, which only capitals write
_ONE = (
    rf"(?:\((?P<bracket>{_NUMBER}[a-z]?)\)"
    rf"|(?P<plain>{_NUMBER}(?:[a-z]{_ENDS})?){_PARTS}{_ENDS}"
    rf"|(?P<roman>(?-i:[IVXLC]+)){_ENDS})"
)
_HEAD = re.compile(rf"(?<![^\W_])(?P<word>{_WORDS})\s*{_ONE}", re.IGNORECASE)
# what goes on with a list or a range: "and 3", ", 3", " to 6", "-(21)"
_NEXT = re.compile(
    r"(?P<sep>\s?[-‒–—]\s?|\s+(?:to|through|bis)\s+|\s*,\s*(?:(?:and|or|und|oder|&)\s+)?"
    rf"|\s+(?:and|or|und|oder|&|sowie|bzw\.)\s+){_ONE}",
    re.IGNORECASE,
)
_RANGE = frozenset(("-", "‒", "–", "—", "to", "through", "bis"))
_LONGEST_RANGE = 30
# a formula's number alone in brackets refers to it only after one of these words; anywhere
# else it counts things ("(1) reading"), or is no reference at all ("O(1)")
_CUE = re.compile(
    r"(?<![^\W_])(?:by|from|using|via|see|into|in|problem|inequality|system|constraint"
    r"|expression|relation|identity|nach|aus|mit|siehe|gemäß|ungleichung|bedingung)"
    rf"\s+\((?P<bracket>{_NUMBER}[a-z]?)\)",
    re.IGNORECASE,
)
_BARE = re.compile(rf"\(({_NUMBER}[a-z]?)\)")
# another work's item, after it: "of [12]", "in Smith et al. (2019)", "aus Müller (2019)"
_OTHER_WORK = re.compile(
    r"\s+(?:of|in|from|von|aus|bei)\s+(?:(?:Refs?\.|reference)\s*)?"
    r"(?:\[\d|(?-i:[A-ZÄÖÜ])[\w'’-]+(?:\s+(?:and|und|&)\s+(?-i:[A-ZÄÖÜ])[\w'’-]+"
    r"|\s+et\s+al\.?)?,?\s*(?:[\[(]\d|et\s+al))",
    re.IGNORECASE,
)
# a supplement's item, whose numbers start anew, after it: "in the supplementary material";
# "in the Appendix" and "im Anhang" are the document's own
_IN_SUPPLEMENT = re.compile(
    r"\s+(?:of|in|from)\s+(?:the\s+|our\s+)?(?:online\s+)?"
    r"(?:supplement|supporting\s+information|SI\b|ESM\b)"
    r"|\s+(?:im|in|aus|des|der)\s+(?:den\s+|der\s+)?(?:online-?)?"
    r"(?:zusatzmaterial|supplement|ergänzend)",
    re.IGNORECASE,
)
# ... and before it: "Supplementary Fig. 3", "Extended Data Fig. 2"
_SUPPLEMENT = re.compile(
    r"(?:\bsupplement(?:ary|al)|\bsuppl?\.|\bsupporting|\bextended\s+data|\bergänzende[nr]?"
    r"|\bonline)\s+$",
    re.IGNORECASE,
)
# another work's item, before it: "their Figure 2", "[12, Fig. 3]", "(Smith 2020, Fig. 3)"
_THEIRS = re.compile(
    r"(?:\btheir|\bhis|\bher|\bihre[mnrs]?|\bderen|\bdessen|\[\d[\d,\s–-]*,"
    r"|\(\w[^()]*\d{4}[a-z]?,)\s*$",
    re.IGNORECASE,
)
_BEFORE = 60  # characters looked at before a reference for another work or a supplement


@dataclass(frozen=True)
class Reference:
    """One item a text names: `kind` ("figure", "table", "algorithm", "listing" or
    "formula") and its `number` as printed ("3", "3a", "II", "A.3"), named by characters
    `start` to `end`, from the label word to the end of its list ("Figures 2 and 3")."""

    start: int
    end: int
    kind: str
    number: str


def references(text: str) -> list[Reference]:
    """The items `text` names by a label word and a number, and the formulas it names by
    a number in brackets after a cue word, one each, in text order."""
    found: list[Reference] = []
    labelled: list[tuple[int, int]] = []
    at = 0
    while match := _HEAD.search(text, at):
        at = match.end()
        written = match["word"]
        word = re.sub(r"[-­\s]", "", written).lower()
        after = text[match.start() + len(written) : match.start() + len(written) + 1]
        if not word.endswith(".") and not after.isspace() and after != "(":
            continue  # "Figure3" is a name, not a reference
        if match["roman"] and not written[0].isupper():
            continue  # "in the table I built"
        numbers, end = _list(text, match, word in _PLURAL)
        at = end
        labelled.append((match.start(), end))
        if _others(text, match.start(), end):
            continue
        found += [Reference(match.start(), end, _KIND[word], number) for number in numbers]
    uncued: dict[str, list[int]] | None = None
    for match in _CUE.finditer(text):
        start = match.start("bracket") - 1
        if any(a < match.end() and start < b for a, b in labelled):
            continue
        numbers, end = [match["bracket"]], match.end()
        while (more := _NEXT.match(text, end)) and more["bracket"]:
            numbers.append(more["bracket"])
            end = more.end()
        if uncued is None:
            uncued = _uncued(text)
        if _counts_things(start, end, numbers[-1], uncued):
            continue
        found += [Reference(start, end, "formula", number) for number in numbers]
    found.sort(key=lambda reference: reference.start)  # stable: a list keeps its order
    return found


def _number(match: re.Match[str]) -> str:
    return match["bracket"] or match["plain"] or match["roman"]


def _list(text: str, first: re.Match[str], plural: bool) -> tuple[list[str], int]:
    """The numbers of the list or range that starts with `first`, and where it ends. Every
    number of a list is written alike: all in brackets or none, all Roman or none."""
    numbers, end = [_number(first)], first.end()
    bracketed, roman = bool(first["bracket"]), bool(first["roman"])
    while more := _NEXT.match(text, end):
        if bool(more["bracket"]) != bracketed or bool(more["roman"]) != roman:
            break
        sep = more["sep"].strip().lower()
        if sep.startswith(",") and not (plural or bracketed):
            break
        number = _number(more)
        if sep in _RANGE and numbers[-1].isdigit() and number.isdigit():
            low, high = int(numbers[-1]), int(number)
            if not low < high <= low + _LONGEST_RANGE:
                break  # no range: "Table 2-2019"
            numbers += [str(n) for n in range(low + 1, high)]
        numbers.append(number)  # a range of lettered numbers names its two ends
        end = more.end()
    return numbers, end


def _others(text: str, start: int, end: int) -> bool:
    """True if the reference at `start` to `end` names another work's item or a
    supplement's."""
    before = text[max(0, start - _BEFORE) : start]
    return bool(
        _OTHER_WORK.match(text, end)
        or _IN_SUPPLEMENT.match(text, end)
        or _SUPPLEMENT.search(before)
        or _THEIRS.search(before)
    )


def _counts_things(start: int, end: int, last: str, uncued: dict[str, list[int]]) -> bool:
    """True if the next number after `last` stands in brackets elsewhere, outside this list
    (`start` to `end`) and with no cue word before it: "by (1) reading and (2) writing"
    counts steps. `uncued` holds where each number stands in brackets with no cue word."""
    if not last.isdigit():
        return False
    return any(not start <= at < end for at in uncued.get(str(int(last) + 1), ()))


def _uncued(text: str) -> dict[str, list[int]]:
    """Where each number stands in brackets with no cue word before it."""
    found: dict[str, list[int]] = {}
    for match in _BARE.finditer(text):
        if not _CUE.search(text[max(0, match.start() - 15) : match.end()]):
            found.setdefault(match[1], []).append(match.start())
    return found


# ---- the items of a document ----------------------------------------------------------------

_READ_KINDS = frozenset({BlockKind.PARAGRAPH, BlockKind.HEADING, BlockKind.LIST_ITEM})
_LABEL = re.compile(r"(\S+)\s+(\S+)")
_LINK = "link:"


@dataclass(frozen=True)
class Named:
    """Where block `block` names an item, characters `start` to `end` of its text, and the
    blocks it may be: every figure, table, formula or code block printing that label, in
    reading order, or the one an EPUB link points at. `kind` is what the label calls it
    ("algorithm" for a figure printing Algorithm 1), or, for a link, its block's kind
    ("listing" for a code block)."""

    block: int
    start: int
    end: int
    items: tuple[int, ...]
    kind: str


def labels(document: Document) -> dict[tuple[str, str], list[int]]:
    """Each printed label, as (kind, number), with the blocks that print it, in reading
    order: a caption's label names the block it describes, by the caption's word (a figure
    holding Algorithm 1 and Figure 1 is both), and a formula's number names the formula."""
    found: dict[tuple[str, str], list[int]] = {}
    for block in document.blocks:
        if block.kind is not BlockKind.CAPTION or block.describes is None or not block.label:
            continue
        match = _LABEL.fullmatch(block.label)
        kind = _KIND.get(match[1].lower()) if match else None
        if match and kind:
            items = found.setdefault((kind, _key(match[2])), [])
            if block.describes not in items:
                items.append(block.describes)
    for number, block in enumerate(document.blocks):
        if block.kind is BlockKind.FORMULA and block.label:
            found.setdefault(("formula", _key(block.label)), []).append(number)
    for items in found.values():
        items.sort()
    return found


def _key(number: str) -> str:
    """A number as labels are compared: "A.3" and "A3" are one."""
    return re.sub(r"(?<=[A-Za-z])\.(?=\d)", "", number)


def resolve(found: Mapping[tuple[str, str], list[int]], reference: Reference) -> list[int]:
    """The blocks printing the label `reference` names: its exact number first ("16a"),
    else the item a part belongs to ("3a" is part of Figure 3)."""
    key = _key(reference.number)
    exact = found.get((reference.kind, key))
    if exact:
        return exact
    return found.get((reference.kind, re.sub(r"(?<=\d)[a-z]$", "", key)), [])


def named_items(document: Document) -> list[Named]:
    """Every place the read text names an item that the document holds, by its label or
    by an EPUB link, in reading order. Captions (about their own item), footnotes (the voice
    may skip them), furniture and the items' own text are not read for references."""
    found = labels(document)
    owners: dict[str, int] = {}
    for number, block in enumerate(document.blocks):
        for part in block.parts:
            owners[part.item] = number
    lines = {line.id: line for page in document.content.pages for line in page.lines}
    named: list[Named] = []
    for number, block in enumerate(document.blocks):
        if block.kind not in _READ_KINDS:
            continue
        here = [
            Named(number, reference.start, reference.end, tuple(items), reference.kind)
            for reference in references(block.text)
            if (items := resolve(found, reference))
        ]
        here += _linked(document, block, number, lines, owners)
        here.sort(key=lambda name: name.start)
        named += here
    return named


def _linked(
    document: Document,
    block: Block,
    number: int,
    lines: Mapping[str, TextLine],
    owners: Mapping[str, int],
) -> Iterator[Named]:
    """The EPUB links of `block` to an item: a run whose `link:` points into a figure,
    table, formula or code block, or into a caption that describes one, whatever its words.
    Runs next to each other with one link are one."""
    runs: list[tuple[int, int, int]] = []  # start, end, item
    for part in block.parts:
        line = lines.get(part.item)
        if line is None or block.text[part.start : part.start + len(line.text)] != line.text:
            continue
        at = part.start
        for run in line.runs:
            target = next((tag[len(_LINK) :] for tag in run.tags if tag.startswith(_LINK)), None)
            item = _item_of(document, owners.get(target)) if target else None
            if item is not None and item != number:
                if runs and runs[-1][2] == item and runs[-1][1] == at:
                    runs[-1] = (runs[-1][0], at + len(run.text), item)
                else:
                    runs.append((at, at + len(run.text), item))
            at += len(run.text)
    for start, end, item in runs:
        kind = document.blocks[item].kind
        yield Named(number, start, end, (item,), "listing" if kind is BlockKind.CODE else str(kind))


def _item_of(document: Document, block: int | None) -> int | None:
    """The item a link into `block` names: the block itself if it is one, the block a
    caption describes, else none."""
    if block is None:
        return None
    target = document.blocks[block]
    if target.is_placeholder:
        return block
    if target.kind is BlockKind.CAPTION:
        return target.describes
    return None
