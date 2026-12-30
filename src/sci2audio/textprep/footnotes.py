"""Footnotes: marks left out of the running text, notes read after their mark's sentence (TP-05).

A note is introduced by its mark ("Footnote 1.", in a German job "Fußnote 1.", #212), and its
mark is left out of the running text. `FootnotePlaceStep` (#213, D-558) then moves the note's
block to where the white space after the sentence holding its mark starts, by the utterance
cutter's sentence rule on the block's text without its marks, or to the block's end if that
sentence runs on. A note whose mark is not found, whose mark stands only in another note, or
whose place another rule rewrote, is read where layout placed it (the foot of its column, in
reading order), as before #213.

Two categories (D-142): "Footnotes" (on by default) holds `FootnoteStep`, which removes the
marks and introduces the notes; "Footnote texts" (off by default) holds `FootnoteTextStep`,
which removes every note, so switching it on leaves all footnotes out. Its whole-block
removals run first and claim the notes' blocks, so the introductions are then set aside
(D-128); the marks stay out either way.

A mark is found from what extraction recorded (D-143): a run of its own that is tagged as a
superscript (EPUB, Markdown), set smaller than the block's main size (PDF) or set in that
size but raised over the run beside it (a superior figure, #212), whose text is the label of
a note on the same page (a printed asterisk matches a note marked by the asterisk operator),
after a word of at least two letters (digits may follow: "Ahmad3" before an asterisk mark),
closing punctuation (the German closing quote too) or a bound inside a confidence interval's
bracket ("CI [1¹, 2]", #1493), and not followed by a maths operator. So "N3" and "|N|3" in a
formula set in line stay. Each label is taken once per page, at its
first match in reading order. A note whose mark is not found is still read.

EPUB and Markdown tie a mark to its note by tags instead (D-428): a run tagged
`role:doc-noteref` or `epub:noteref` whose `link:` points at an item of a FOOTNOTE block is a
**linked mark**. It is removed wherever the note stands (another page, an Endnotes chapter),
every time it is used (D-421), in body text and in notes alike (D-420), without the four
conditions above; a noteref linking anywhere else, or to the note it stands in, is read as
printed (D-423), and the printed-label rule never looks at a noteref run. A note whose own
label is "" is introduced by its first linked mark in reading order (D-425), a mark printed
in brackets by what is inside them: "[1]" gives "Footnote 1." (D-422). A back-link in a note
(`role:doc-backlink`, `epub:backlink`, the "↩" back to the mark) is removed with the white
space before it (D-424); a note that holds nothing else gets no introduction.

`AffiliationMarkStep` (#93) removes the marks that tie an author to an affiliation in a
paper's title block ("Jianfeng Chi¹˒²", "¹Meta AI"), in the same "Footnotes" category. The
title block is the first page's PARAGRAPH blocks up to the first heading. A mark there is a
run of digits, commas and note symbols, or a single letter that both ends a name and opens an
affiliation ("Roeᵃ", "ᵃAI Lab", #1372), set small and raised (a `sup` tag, or the size and
rise the footnote marks use), that is no footnote mark, and that stands after a name or
before an affiliation (`_after_name`, `_before_affiliation`). A mark before an affiliation
counts only after the author line: once a mark after a name (or a footnote mark after a
name) has been seen in the title block, so a title's "¹³CO and C¹⁸O" keeps its mass
numbers (#448). A title's note mark, the mark that ends a title paragraph before the author
line glued to its last word or to punctuation after it ("Taurus¹", "Is Taurus?¹", "Gaia
DR3¹", `_title_notes`), goes and opens no author line, so a subtitle's "¹³CO" keeps its
mass number (#586, #1372). Affiliation numbers printed in the text's
own size (JOSS: "1 Center for Neural Science") go only where the author line vouches for
them (#431): in the paragraphs right after a paragraph whose marks after names the step
removed, a number opening the first of them, and each one after it that stands alone before
a capitalised word (or at a paragraph's end, before a paragraph that opens with one), when
those numbers are the marks' numbers, each once and in ascending order, the whole list
found. Any other number in the title block ("2 participants") is read.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping
from functools import cache

from sci2audio.core import (
    Block,
    BlockKind,
    Document,
    Edit,
    EditKind,
    Item,
    Page,
    Span,
    TextLine,
    TextRun,
)
from sci2audio.textprep.furniture import HiddenRunStep, removed_span
from sci2audio.textprep.raised_powers import is_power
from sci2audio.textprep.references import numbered_entries
from sci2audio.textprep.steps import ANY_LANGUAGE, Category, Stage, StepContext, TextStep
from sci2audio.textprep.utterances import sentence_end
from sci2audio.textprep.wording import Wording, with_footnote_hint, wording_for
from sci2audio.textprep.wordlists import units

# a run this much smaller than the block's main size is set small (layout's size_change)
SMALLER = 0.08
# a run raised this many em above the text next to it on its line is a superior figure set in
# the text's own size (layout's footnote_mark_rise, D-507; #212)
RISE = 0.1
# the kinds of block whose text can hold a footnote mark
MARKED_KINDS = frozenset(
    {BlockKind.PARAGRAPH, BlockKind.HEADING, BlockKind.CAPTION, BlockKind.LIST_ITEM}
)
# the tags of a mark that links to its note, and of a note's link back to its mark (D-307)
NOTEREF_TAGS = frozenset({"role:doc-noteref", "epub:noteref"})
BACKLINK_TAGS = frozenset({"role:doc-backlink", "epub:backlink"})
# the kinds of block whose text can hold a linked mark (D-420)
LINKED_KINDS = MARKED_KINDS | {BlockKind.FOOTNOTE}
_LINK = "link:"
# also the closing quotes: U+2019, U+201D (English), U+201C, U+2018, U+00AB (German) and U+00BB
# (Swiss guillemets close with it; #212, #248), and the single guillemets U+203A and U+2039
# that quote inside them (#333)
_CLOSING = frozenset(".,;:!?)]}\u2019\u201d\u201c\u2018\u00ab\u00bb\u203a\u2039\"'")
_OPERATORS = frozenset("+=−×·|<>≤≥∈∉⊂⊆∑∏/^_")  # noqa: RUF001 (the minus sign is meant)
_WORD_END = re.compile(r"[^\W\d_]{2,}\d*\Z")  # two letters or more, then maybe digits
_SPOKEN_MARK = re.compile(r"[0-9A-Za-z]+")  # a mark that can be read: a number or letters
_MASS_NUMBER = re.compile(r"[0-9]{1,3}")  # an isotope's mass number has at most three digits
_EXPONENT = re.compile(r"[0-9]{1,3}")  # a raised exponent after a number: "10⁴", #576
_SIGNED_EXPONENT = re.compile(r"[\u2212+-][0-9]{1,3}")  # "(I - P)⁻¹", "A⁻¹", "10⁻³": #589
_SUPERSCRIPT = str.maketrans("0123456789\u2212-+", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁻⁺")
_BRACKETED = re.compile(r"\[([^\[\]]+)\]|\(([^()]+)\)")  # "[1]" or "(1)": one pair
# "CI" or "KI" (a German job's), maybe a plural, "=" or ":", then an interval's bracket up to
# a bound, maybe the separator and the second bound: what stands before a mark inside the
# interval ("95% CI [1", "KI [1,2; 3,4")
_IN_INTERVAL = re.compile(
    r"(?<![\w\u2032'])[CK]Is?\s*(?:[=:]\s*)?[\[(]\s*[-+\u2212]?[0-9][0-9.,]*"
    r"(?:\s*[,;]\s*[-+\u2212]?[0-9][0-9.,]*)?\Z"
)
_INTERVAL_LOOK = 60  # how far back the bracket of an interval may open
# what a mark's removal says about its note (#213)
_READ_AFTER = "the note is read after the sentence that holds it"

# superscript citations (#100): the citations step's languages, which it cannot give here
# (it imports this module)
CITATION_LANGUAGES = frozenset({"en", "de"})
_DIGIT = "⁰¹²³⁴-⁹"  # the superscript digits
# superscript digits, maybe a list or range of them: "¹²", "¹˒³", "²⁻⁴", "¹,¹²", or with an
# en dash between them
_DASHES = "".join(map(chr, range(0x2010, 0x2014)))  # the Unicode hyphens and the en dash
_SUPERSCRIPT_DIGITS = re.compile(rf"[{_DIGIT}]+(?:[,˒⁻{_DASHES[-1]}-][{_DIGIT}]+)*")
_PLAIN_SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻˒", "0123456789-,")
_CITED_NUMBER = r"[1-9][0-9]{0,3}"
_CITED_DASH = rf"[{_DASHES}-]"
_CITED_ITEM = re.compile(rf"({_CITED_NUMBER})(?:\s*{_CITED_DASH}\s*({_CITED_NUMBER}))?")
_ONE_ITEM = rf"{_CITED_NUMBER}(?:\s*{_CITED_DASH}\s*{_CITED_NUMBER})?"
# items joined by commas, or by white space alone: superscripts with only a space between
# them are one list (#1506)
_CITED = re.compile(rf"{_ONE_ITEM}(?:(?:\s*,\s*|\s+){_ONE_ITEM})*")
# the running text cites the list by bracket number: "[5]", "[1, 3]", "[2-4]" (#1506)
_BRACKET_CITATION = re.compile(rf"\[\s*({_ONE_ITEM}(?:\s*,\s*{_ONE_ITEM})*)\s*\]")
# what may stand between two superscripts of one citation: nothing, a comma or a dash, or a
# comma and a space ("before¹, ²"): one list, all or nothing
_JOINS = frozenset({"", ",", "˒", "-", *_DASHES})
_LIST_GAP = re.compile(r"[,˒]\s")
# between two superscripts found the same way, white space alone joins them too (#1506)
_SPACE_GAP = re.compile(r"\s+")
_ANY_DIGIT = re.compile(rf"[0-9{_DIGIT}]")
_LOOKED_AT = 80  # characters read on each side of a superscript
# a comma or dash that joins a superscript to a plain number: "¹,12", "12, ¹"
_NUMBER_JOINED_AFTER = re.compile(rf"[,˒{_DASHES}-]\s?[0-9{_DIGIT}]")
_NUMBER_JOINED_BEFORE = re.compile(rf"[0-9{_DIGIT}][,˒{_DASHES}-]\s?\Z")
# a document cites by superscript when its candidates name at least this share of the list's
# entries; below it a superscript after a word is more likely an exponent (#100)
_CITED_SHARE = 0.5
# ... and when they stand in at least this many places: a short list's two exponents, or one
# range naming the whole list, are no such evidence (#1506)
_CITED_PLACES = 3
# maths functions and spelled-out Greek letters: a superscript after one is an exponent
# ("log² n", "sin² x", "chi²", "sigma²"), in English and German text alike
_GREEK = (
    "alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu "
    "xi omicron pi varpi rho varrho sigma varsigma tau upsilon phi varphi chi psi omega"
)
_TRIGONOMETRIC = ("sin", "cos", "tan", "cot", "sec", "csc")
_FUNCTIONS = frozenset(
    [
        *_GREEK.split(),
        *_TRIGONOMETRIC,
        *(f"{name}h" for name in _TRIGONOMETRIC),
        *(f"arc{name}" for name in _TRIGONOMETRIC),
        *(f"arc{name}h" for name in _TRIGONOMETRIC),
        *(f"ar{name}h" for name in _TRIGONOMETRIC),
        *(f"a{name}" for name in _TRIGONOMETRIC),
        *(f"a{name}h" for name in _TRIGONOMETRIC),
        *("log", "ln", "lg", "lb", "exp", "erf", "erfc", "det", "tr"),
        *("max", "min", "sup", "inf", "lim", "arg", "mod", "dim", "deg"),
    ]
)
# a citation stands after closing punctuation, but not after a bracket: "(a+b)²" (#100)
_CITATION_AFTER = _CLOSING - frozenset(")]}")
_WORD_BEFORE = re.compile(r"[^\W\d_]+\Z")
_NUMBER_END = re.compile(r"[0-9]\s*\Z")
_TIMES = "·×*"  # noqa: RUF001 (the multiplication sign is meant)
_MIN_WORD = 3  # "mc²", "cm³", "xy²": a shorter word is maths or a unit
_UNIT_AFTER_NUMBER = 4  # letters a word right after a number may have and be a unit: "5 lux²"
# units whose powers print in superscript that the units step does not list
_POWERED_UNITS = frozenset({"deg", "rad", "arcmin", "arcsec", "kpc", "Mpc", "Gpc"})
# unit names nobody squares that are everyday words or a name, so a raised 2 or 3 after one is a
# citation: "in the last century²", "as Weber³ argues" (#2958)
_NEVER_RAISED = frozenset(
    [
        *("century", "centuries", "decade", "decades", "lux", "lumen", "lumens", "weber"),
        *("jahrhundert", "jahrhunderte", "jahrzehnt", "jahrzehnte", "dekade", "dekaden"),
        *("webers", "atmosphäre", "atmosphären"),
    ]
)


class FootnoteTextStep(TextStep):
    """Leave every footnote out; its category is off unless the user turns it on."""

    id = "footnote-texts"
    languages = (ANY_LANGUAGE,)
    category = Category.FOOTNOTE_TEXTS
    stage = Stage.BLOCK

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return [
            Edit(
                Span(index, 0, len(block.text)),
                EditKind.REMOVE,
                reason=f"{_name(block)} is left out (all footnotes are left out)",
                step=self.id,
            )
            for index, block in enumerate(document.blocks)
            if block.kind is BlockKind.FOOTNOTE and block.text
        ]


def found_marks(document: Document, context: StepContext) -> dict[int, list[tuple[int, int]]]:
    """The footnote marks the footnotes step removes, by block: the earlier inline steps read
    the text without them, as a second run does ("bzw.¹", "z. B.¹", "Abschnitt 2.¹"; #316,
    D-577). Each step finds them again; no cache is shared between steps (D6). None while
    the "Footnotes" category is switched off: the marks then stay and are read (D-595)."""
    return _found(document, context)[0]


ByBlock = dict[int, list[tuple[int, int]]]


def _found(document: Document, context: StepContext) -> tuple[ByBlock, ByBlock]:
    """The footnote marks the footnotes step removes (`found_marks`) and the notes' labels,
    each by block, from one run of the step. A note's label is the printed one the step
    replaces by its hint or leaves out, or the hint a note already starts with, which a
    second run sees in its place (`hint_spans`): the steps read a note without it, so "1 J.
    Smith" is no "1 joule" (#2353), and "Note 12 m" no "12 metres" on either run. None while
    the "Footnotes" category is off: the labels are then read as printed (D-595)."""
    step = FootnoteStep()
    if not step.handles(context.language) or step.category in context.switched_off:
        return {}, {}
    _, pairs, printed = step._marked(document, context)
    labels = _by_block(printed)
    for index, spans in hint_spans(document, context).items():
        labels.setdefault(index, []).extend(spans)
    return _by_block(edit for edit, _ in pairs), labels


def marks_by_kind(
    document: Document, context: StepContext
) -> tuple[ByBlock, ByBlock, ByBlock, ByBlock, ByBlock, ByBlock]:
    """What the inline steps read a block without, as a second run reads it (D-577), each
    kind by block and found once: the footnote marks (`found_marks`), the hidden runs (#193),
    the affiliation marks (#93), the superscript citations (`superscript_citations`, #100),
    the notes' back-links (#1568) and the notes' labels (#2353), each following its own
    step's switch. The second-run view (`readings.second_run`) reads them kind by kind; no
    other step asks for them here."""
    marks, labels = _found(document, context)
    back_links = _found_back_links(document, context)
    hidden_on = HiddenRunStep.category not in context.switched_off
    affiliations_on = AffiliationMarkStep.category not in context.switched_off
    hidden = _by_block(HiddenRunStep().find(document, context)) if hidden_on else {}
    affiliations = (
        _by_block(AffiliationMarkStep().marks(document, marks)) if affiliations_on else {}
    )
    # with both switches on, what is removed already is what the citations must not overlap
    # (the Footnotes switch holds the footnote and the affiliation marks)
    taken: ByBlock | None = None
    if hidden_on and affiliations_on:
        taken = {}
        for spans in (marks, hidden, affiliations):
            for index, kind in spans.items():
                taken.setdefault(index, []).extend(kind)
    citations = superscript_citations(document, context, taken)
    return marks, hidden, affiliations, citations, back_links, labels


def _found_back_links(document: Document, context: StepContext) -> ByBlock:
    """The back-links the footnotes step removes, by block: a step that reads a note reads
    it without them, as a second run does, so an "Ebd." before a "↩" ends its sentence and a
    "[1]" back to the mark is no citation (#1568). None while the "Footnotes" category is
    off: the back-links then stay and are read, as the marks are (D-595)."""
    step = FootnoteStep()
    if not step.handles(context.language) or step.category in context.switched_off:
        return {}
    items = document.content.items()
    return _by_block(
        edit
        for index, block in enumerate(document.blocks)
        if block.kind is BlockKind.FOOTNOTE
        for edit in step._backlinks(items, index, block)
    )


def _by_block(edits: Iterable[Edit]) -> ByBlock:
    spans: ByBlock = {}
    for edit in edits:
        spans.setdefault(edit.span.block, []).append((edit.span.start, edit.span.end))
    return spans


def superscript_citations(
    document: Document,
    context: StepContext,
    taken: Mapping[int, Collection[tuple[int, int]]] | None = None,
) -> dict[int, list[tuple[int, int]]]:
    """Where the citations step removes a superscript citation, by block (#100, Nature
    style): a superscript number, or a list or range of them ("12", "1,3", "12-15"), that
    names only entries of the document's numbered reference list (`numbered_entries`), and
    stands where a footnote mark could, glued after a word or after closing punctuation.

    A superscript is a run tagged `sup`, set small and raised, or raised in the text's own
    size (as a footnote mark is found), or superscript digits in the text ("before.¹²"; the
    `^{12}` notation is no superscript). Runs side by side, or with a comma or dash between
    them (a comma and a space too: "before¹, ²"), are one, and so are two found the same way
    (both raised runs, or both superscript digits) with only white space between them
    ("before¹ ²", #1506). It is read as printed, as before, unless all of this holds:

    - the Citations category is on and the job's language is English or German;
    - the list numbers its entries 1 to N without a gap, and every number cited is one of
      them (all or nothing);
    - it matches no footnote: no single number of it (a range's are none) is the label of
      a note on its page, it is no noteref, and it is no footnote mark, affiliation mark or
      hidden run, whatever the Footnotes switch says (the footnote wins);
    - it stands outside the reference list, in running text (`MARKED_KINDS`);
    - before it, with nothing between, closing punctuation other than a bracket, or a word
      of three letters or more that is no unit symbol ("cm³", "100 deg²"), no maths
      function or spelled-out Greek letter ("log² n", "sin² x", "sigma²"), not a unit's
      name in full before a "2" or "3" ("5 metres²"), and not glued to a number or a maths
      sign; a word of up to four letters right after a number is taken for a unit too. So
      exponents ("10²", "x²", "(a+b)²"), isotopes ("¹⁴C") and marks at a block's start or
      after "(" are read;
    - after it the block ends, or white space or closing punctuation follows, and no maths
      sign (`_not_maths`): "Ca²⁺" and "size² + 1" are read;
    - no comma or dash joins it to a number before or after it, which a second run, seeing
      no run tags, would cut off another way;
    - the document cites by superscript: the superscripts that pass all the above stand in
      at least three places (`_CITED_PLACES`) and name, their lists' and ranges' numbers
      counted, at least half of the list's entries (`_CITED_SHARE`), and the running text
      cites none of the list's entries by bracket number ("[5]", "[1, 3]"; `_cites_by_
      bracket`), since a paper cites one way (#1506). A paper that cites its list as "[12]"
      or by author and year names few of them, and every exponent after a word there is
      read as printed. Inside a document that passes, an exponent after any other word
      ("rate²") is taken for a citation: the accepted risk. With the "Reference list"
      category off (the list kept) the brackets are no evidence, since a second run over
      the script, which no longer holds them, judges the superscripts again (#1907).

    The white space a raised run carries goes with it unless it is the only space between
    it and the word after it (`_removed_span`). `taken` is what the footnote and
    affiliation marks and the hidden runs cover, when the caller found it already.
    """
    language = context.language.split("-", 1)[0].lower()
    if Category.CITATIONS in context.switched_off or language not in CITATION_LANGUAGES:
        return {}
    entries, listed = numbered_entries(document, context.language)
    if not entries:
        return {}
    items = document.content.items()
    labels = _note_labels(document, items)
    candidates: list[tuple[int, int, int, set[int]]] = []  # block, start, end, numbers named
    for index, block in enumerate(document.blocks):
        if index in listed or block.kind not in MARKED_KINDS or not block.text.strip():
            continue
        text = block.text
        for start, end in _superscripts(items, block):
            cited = _cited(text[start:end], entries)
            if (
                cited is not None
                and _stands_as_citation(text, start, end)
                and not _labels_a_note(cited[1], _page_at(items, block, start), labels)
            ):
                candidates.append((index, start, end, cited[0]))
    # the marks only take candidates away, so a document that fails on all of them fails
    # anyway, and the marks need not be found for it
    if not _cites_by_superscript(candidates, entries):
        return {}
    if taken is None:
        taken = _taken(document, context)
    kept = [
        (index, start, end, named)
        for index, start, end, named in candidates
        if not any(s < end and start < e for s, e in taken.get(index, ()))
    ]
    if not _cites_by_superscript(kept, entries) or (
        _brackets_are_evidence(context) and _cites_by_bracket(document, entries, listed, taken)
    ):
        return {}
    found: dict[int, list[tuple[int, int]]] = {}
    for index, start, end, _ in kept:
        found.setdefault(index, []).append(_removed_span(document.blocks[index].text, start, end))
    return found


def _taken(document: Document, context: StepContext) -> dict[int, list[tuple[int, int]]]:
    """What the footnote marks, the affiliation marks and the hidden runs cover, by block,
    whatever their switches say."""
    marks: dict[int, list[tuple[int, int]]] = {}
    for edit, _ in FootnoteStep().marked(document, context)[1]:
        marks.setdefault(edit.span.block, []).append((edit.span.start, edit.span.end))
    taken = {index: list(spans) for index, spans in marks.items()}
    others = [
        *AffiliationMarkStep().marks(document, marks),
        *HiddenRunStep().find(document, context),
    ]
    for edit in others:
        taken.setdefault(edit.span.block, []).append((edit.span.start, edit.span.end))
    return taken


def _cites_by_superscript(
    candidates: Iterable[tuple[int, int, int, set[int]]], entries: int
) -> bool:
    """The candidates stand in at least `_CITED_PLACES` places and name at least
    `_CITED_SHARE` of the list's entries."""
    named: set[int] = set()
    places = 0
    for *_, numbers in candidates:
        named |= numbers
        places += 1
    return places >= _CITED_PLACES and len(named) >= _CITED_SHARE * entries


def _brackets_are_evidence(context: StepContext) -> bool:
    """Whether a bracket citation may shut the gate: only while the reference list goes. A
    first run removes a bracket citation or reads it as "reference 5", so a second run over
    its script never sees the bracket; with the list gone too, that run finds no numbered
    list and judges no superscript again, but with the list kept it would judge them without
    the bracket, and the two runs must read alike (D-577, #1907)."""
    return Category.REFERENCES not in context.switched_off


def _cites_by_bracket(
    document: Document,
    entries: int,
    listed: Collection[int],
    taken: Mapping[int, Collection[tuple[int, int]]],
) -> bool:
    """The running text outside the list cites one of its entries by bracket number: a
    square bracket of numbers, lists and ranges that all lie in 1 to `entries`, which is no
    footnote mark, affiliation mark or hidden run, and stands after no maths sign (#1506)."""
    for index, block in enumerate(document.blocks):
        if index in listed or block.kind not in MARKED_KINDS or "[" not in block.text:
            continue
        for bracket in _BRACKET_CITATION.finditer(block.text):
            start, end = bracket.span()
            if any(s < end and start < e for s, e in taken.get(index, ())):
                continue
            before = block.text[max(0, start - _LOOKED_AT) : start].rstrip()
            if before[-1:] and before[-1] in _OPERATORS:
                continue
            if _cited(bracket[1], entries) is not None:
                return True
    return False


def _removed_span(text: str, start: int, end: int) -> tuple[int, int]:
    """What a superscript citation's removal takes: the superscript with the white space its
    run carries, but the space on its side when a word follows it right after the run
    ("before." and a raised "12 " before "Then" keeps "before. Then")."""
    printed = text[start:end]
    first = start + len(printed) - len(printed.lstrip())
    last = start + len(printed.rstrip())
    following = text[end : end + 1]
    if following and not following.isspace() and following not in _CLOSING:
        if last < end:
            return start, last
        if first > start:
            return first, end
    return start, end


def _superscripts(items: Mapping[str, tuple[Page, Item]], block: Block) -> list[tuple[int, int]]:
    """Where the block prints a superscript, in text order: raised runs (runs side by side
    one) and superscript digits, and two of them with a comma or dash, or a comma and a
    space, between as one."""
    lines = list(_lines(items, block))
    main = _main_size(run for _, _, line in lines for run in line.runs)
    spans: list[tuple[int, int]] = []
    for _, offset, line in lines:
        runs = line.runs
        for k, run in enumerate(runs):
            end = offset + len(run.text)
            neighbours = (runs[k - 1] if k else None, runs[k + 1] if k + 1 < len(runs) else None)
            if (
                run.text.strip()
                and not NOTEREF_TAGS & set(run.tags)
                and (
                    (_set_small(run, main) and _superscript(run, line, main))
                    or _raised(run, neighbours, main)
                )
            ):
                if spans and spans[-1][1] == offset:
                    spans[-1] = (spans[-1][0], end)
                else:
                    spans.append((offset, end))
            offset = end
    # a raised comma or space alone is no superscript: it may only stand between two of them
    spans = [(start, end) for start, end in spans if _ANY_DIGIT.search(block.text, start, end)]
    for digits in _SUPERSCRIPT_DIGITS.finditer(block.text):
        start, end = digits.span()
        if not any(s < end and start < e for s, e in spans):
            spans.append((start, end))
    raised = set(spans)
    joined: list[tuple[int, int]] = []
    last_raised = False
    for start, end in sorted(spans):
        # what stands between the two, white space at the runs' edges counted: a raised " 5"
        # after "¹,³" is no part of that list, as a second run, with no run tags, reads it
        gap = None
        if joined:
            before, after = block.text[joined[-1][0] : joined[-1][1]], block.text[start:end]
            gap = (
                before[len(before.rstrip()) :]
                + block.text[joined[-1][1] : start]
                + after[: len(after) - len(after.lstrip())]
            )
        # white space alone joins two found the same way: one raised run and superscript
        # digits would read apart on a second run, where the run is plain digits
        is_raised = (start, end) in raised
        if gap is not None and (
            gap in _JOINS
            or _LIST_GAP.fullmatch(gap)
            or (_SPACE_GAP.fullmatch(gap) and is_raised == last_raised)
        ):
            joined[-1] = (joined[-1][0], end)
        else:
            joined.append((start, end))
        last_raised = is_raised
    return joined


def _cited(printed: str, entries: int) -> tuple[set[int], list[int]] | None:
    """Every number a superscript names ("1,3-5" → 1, 3, 4, 5) and its single numbers, its
    ranges left out (→ 1), or None if it is no list of numbers and ascending ranges, or
    names a number past the list's `entries`. Only a single number can be a note's mark: no
    note is marked "2-4"."""
    plain = printed.translate(_PLAIN_SUPERSCRIPT).strip()
    if not _CITED.fullmatch(plain):
        return None
    named: set[int] = set()
    singles: list[int] = []
    for item in _CITED_ITEM.finditer(plain):
        first = int(item.group(1))
        last = int(item.group(2) or first)
        if (item.group(2) and last <= first) or last > entries:
            return None
        named.update(range(first, last + 1))
        if not item.group(2):
            singles.append(first)
    return named, singles


def _stands_as_citation(text: str, start: int, end: int) -> bool:
    """The superscript at text[start:end] stands where a citation's does: glued after
    closing punctuation other than a bracket, or after a word of three letters or more that
    is no unit and not glued to a number or a maths sign, and before white space, closing
    punctuation or the block's end, with no maths sign after it (see
    `superscript_citations`)."""
    # as much as the checks look at, so a long block costs linear time
    before = text[max(0, start - _LOOKED_AT) : start]
    last = start + len(text[start:end].rstrip())
    after = text[last : last + _LOOKED_AT]
    # a comma or dash between it and a number: part of a list a second run, which sees no
    # run tags, would cut elsewhere ("noise¹," before a raised "12")
    if _NUMBER_JOINED_BEFORE.search(before) or _NUMBER_JOINED_AFTER.match(after):
        return False
    if not before:
        return False
    if before[-1] not in _CITATION_AFTER:
        word = _WORD_BEFORE.search(before)
        if (
            word is None
            or len(word[0]) < _MIN_WORD
            or word[0] in _unit_symbols()
            or word[0].lower() in _FUNCTIONS
            or (
                text[start:end].strip().translate(_PLAIN_SUPERSCRIPT) in ("2", "3")
                and word[0].lower() in _unit_names()
            )
        ):
            return False
        ahead = before[: word.start()]
        if ahead[-1:] and (ahead[-1].isdigit() or ahead[-1] in _OPERATORS or ahead[-1] in _TIMES):
            return False
        if len(word[0]) <= _UNIT_AFTER_NUMBER and _NUMBER_END.search(ahead):
            return False
    if after and not (after[0].isspace() or after[0] in _CLOSING):
        return False
    return _not_maths(after)


@cache
def _unit_names() -> frozenset[str]:
    """The units' names in full the units step reads, lower case, in English (both
    spellings) and German, with the German powers joined to them ("quadratmeter")."""
    names: set[str] = set()
    for language in ("en", "en-US", "de"):
        listed = units(language)
        if listed is None:
            continue
        powers = (listed.words["square"], listed.words["cubic"])
        for unit in listed.units:
            for name in (unit.singular, unit.plural):
                names.add(name.lower())
                if listed.joined_powers:
                    names.update(f"{power}{name}".lower() for power in powers)
    return frozenset(names) - _NEVER_RAISED


@cache
def _unit_symbols() -> frozenset[str]:
    """The units' printed forms the units step reads in either language, but the words that
    are units only after "per" ("year", "Jahr"), and the powered units it does not list."""
    symbols = set(_POWERED_UNITS)
    for language in ("en", "de"):
        listed = units(language)
        if listed is not None:
            symbols.update(f for unit in listed.units if not unit.per_only for f in unit.printed)
    return frozenset(symbols)


def _note_labels(
    document: Document, items: Mapping[str, tuple[Page, Item]]
) -> set[tuple[int | None, str]]:
    """Each footnote's (page, label); the page is None for a note with no parts."""
    labels: set[tuple[int | None, str]] = set()
    for block in document.blocks:
        if block.kind is BlockKind.FOOTNOTE and block.label.strip():
            page = items[block.parts[0].item][0].number if block.parts else None
            labels.add((page, block.label.strip()))
    return labels


def _labels_a_note(
    numbers: Iterable[int], page: int | None, labels: Collection[tuple[int | None, str]]
) -> bool:
    """A number cited is the label of a note on the page (any page, if either has none)."""
    wanted = {str(number) for number in numbers}
    return any(
        label in wanted and (page is None or where is None or where == page)
        for where, label in labels
    )


def _page_at(items: Mapping[str, tuple[Page, Item]], block: Block, offset: int) -> int | None:
    """The page of the block's line that holds the offset; None if no line does."""
    page = None
    for number, start, line in _lines(items, block):
        if start <= offset < start + len(line.text):
            return number
        if start <= offset:
            page = number
    return page


class FootnoteStep(TextStep):
    """Remove footnote marks from the running text and introduce each note."""

    id = "footnotes"
    languages = ("en", "de")
    category = Category.FOOTNOTES
    stage = Stage.INLINE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return self.marked(document, context)[0]

    def marked(
        self, document: Document, context: StepContext
    ) -> tuple[list[Edit], list[tuple[Edit, int]]]:
        """The step's edits, and each mark it removes with the note block it marks (for the
        footnote-places step, #213)."""
        edits, pairs, _ = self._marked(document, context)
        return edits, pairs

    def _marked(
        self, document: Document, context: StepContext
    ) -> tuple[list[Edit], list[tuple[Edit, int]], list[Edit]]:
        """`marked`, and the edits that take a note's printed label out (#2353)."""
        # the job's own hint, if it has one: its braces are escaped there, never formatted raw;
        # an empty one speaks none (#2333)
        wording = _hint_wording(context)
        items = document.content.items()  # once: it is built anew on every call
        notes = {
            part.item: index
            for index, block in enumerate(document.blocks)
            if block.kind is BlockKind.FOOTNOTE
            for part in block.parts
        }
        found: set[tuple[int, str]] = set()  # (page, label) of every mark taken
        linked: dict[int, str] = {}  # note block -> its first linked mark
        marks: dict[int, list[Edit]] = {}  # block -> its linked-mark removals
        pairs: list[tuple[Edit, int]] = []  # each mark removed, with its note
        if notes:
            for index, block in enumerate(document.blocks):
                if block.kind in LINKED_KINDS:
                    for page, edit, note in self._linked_marks(items, index, block, notes):
                        marks.setdefault(index, []).append(edit)
                        pairs.append((edit, note))
                        mark = document.text_of(edit.span)
                        linked.setdefault(note, mark)
                        if label := document.blocks[note].label:
                            found.add((page, _same(label)))
        edits = []
        printed: list[Edit] = []  # the introductions that take a printed label out
        labels: dict[tuple[int, str], int] = {}  # (page, label) of a note -> its first block
        for index, block in enumerate(document.blocks):
            if block.kind is BlockKind.FOOTNOTE:
                backlinks = list(self._backlinks(items, index, block))
                edits += backlinks
                # the note starts after what is removed: back-links and marks of other notes
                removed = [e.span for e in (*backlinks, *marks.get(index, ()))]
                if edit := self._introduction(index, block, wording, linked.get(index), removed):
                    edits.append(edit)
                    if edit.span.end > edit.span.start:
                        printed.append(edit)
                if block.label and block.parts:
                    key = (items[block.parts[0].item][0].number, _same(block.label))
                    labels.setdefault(key, index)
        for index in sorted(marks):
            edits += marks[index]
        for index, block in enumerate(document.blocks):
            if block.kind in MARKED_KINDS and labels:
                for edit, key in self._marks(items, index, block, labels.keys(), found):
                    edits.append(edit)
                    pairs.append((edit, labels[key]))
        return edits, pairs, printed

    def _linked_marks(
        self,
        items: Mapping[str, tuple[Page, Item]],
        index: int,
        block: Block,
        notes: Mapping[str, int],
    ) -> Iterator[tuple[int, Edit, int]]:
        """Remove-edits for the linked marks in one block, each with the page it stands on
        and the note it links to (D-428). Runs next to each other with the same noteref
        link are one mark."""
        group: list[tuple[int, int, int, str]] = []  # (page, start, end, link) of one mark
        for page, offset, run in [*_runs(items, block), (0, -1, None)]:
            link = _noteref_link(run) if run is not None else None
            if group and (link != group[-1][3] or offset != group[-1][2]):
                if found := self._linked_mark(index, block, group, notes):
                    yield found
                group = []
            if run is not None and link is not None:  # a link is only read from a run
                group.append((page, offset, offset + len(run.text), link))

    def _linked_mark(
        self,
        index: int,
        block: Block,
        group: list[tuple[int, int, int, str]],
        notes: Mapping[str, int],
    ) -> tuple[int, Edit, int] | None:
        page, start, _, link = group[0]
        end = group[-1][2]
        note = notes.get(link)
        if note is None or note == index:  # links elsewhere or to its own note (D-423)
            return None
        text = block.text[start:end]
        mark = text.strip()
        if not mark:
            return None
        start += len(text) - len(text.lstrip())
        return (
            page,
            Edit(
                Span(index, start, start + len(mark)),
                EditKind.REMOVE,
                reason=f"footnote mark {mark} is not read; {_READ_AFTER}",
                step=self.id,
            ),
            note,
        )

    def _backlinks(
        self, items: Mapping[str, tuple[Page, Item]], index: int, block: Block
    ) -> Iterator[Edit]:
        """Remove-edits for a note's back-links, each with the white space before it
        (D-424). Back-link runs next to each other are one."""
        spans: list[list[int]] = []
        for _, offset, run in _runs(items, block):
            if not BACKLINK_TAGS & set(run.tags):
                continue
            end = offset + len(run.text)
            if spans and spans[-1][1] == offset:
                spans[-1][1] = end
            else:
                spans.append([offset, end])
        # where the last back-link edit ends: the next one's white space starts after it. Each
        # edit ends on a letter (rstrip), so this only guards the no-overlap rule (#194).
        taken = 0
        for start, end in spans:
            text = block.text[start:end]
            if not text.strip():
                continue
            end = start + len(text.rstrip())
            while start > taken and block.text[start - 1].isspace():
                start -= 1
            taken = end
            yield Edit(
                Span(index, start, end),
                EditKind.REMOVE,
                reason="the back-link of a footnote is not read",
                step=self.id,
            )

    def _introduction(
        self,
        index: int,
        block: Block,
        wording: Wording | None,
        linked: str | None = None,
        removed: Iterable[Span] = (),
    ) -> Edit | None:
        """The edit that introduces a note: its mark read as "Footnote 1.", or "Footnote."
        put before a note without one; none for a note already introduced or empty.
        `linked` is the first mark that links to the note; `removed` are the spans other
        edits remove from it (back-links, marks of other notes): the note starts after them,
        and a printed mark that overlaps one is not read as the note's mark. An introduction
        with no printed mark to replace goes at the block's own start, before any white
        space: a later step's removal of a link with the white space before it would
        otherwise cover it, and the note would lose it on one run only (#1828).

        With no `wording` (the job's hint is empty, #2333) no hint is spoken: the printed
        mark is only left out, and a note without one is left as it is. A REMOVE, since a
        REPLACE needs a replacement."""
        text = block.text
        lead = _lead(text, removed)
        if lead == len(text):
            return None
        if wording is None:
            # a second run sees the note without its mark but still holding its label, so a
            # mark is only taken where it ends its word ("1 1998" read "1998" twice, D-577)
            end = _printed_end(text, block.label, lead, removed, bounded=True)
            if end is None:
                return None
            return Edit(
                Span(index, lead, end),
                EditKind.REMOVE,
                reason=f"footnote mark {block.label} is not read: no footnote hint is set",
                step=self.id,
            )
        if _introduced(wording).match(_without(text, removed, lead)):
            return None
        label = block.label
        end = _printed_end(text, label, lead, removed)
        if end is not None:
            number = note_number(label)
            spoken = wording.footnote.format(number) if number else wording.footnote_unnamed
            if end < len(text) and not text[end].isspace():
                spoken += " "
            return Edit(
                Span(index, lead, end),
                EditKind.REPLACE,
                reason=f"footnote {label} is introduced by its mark",
                step=self.id,
                replacement=spoken,
            )
        if not label and linked is not None:
            number = note_number(label, linked)
            spoken = wording.footnote.format(number) if number else wording.footnote_unnamed
            return Edit(
                Span(index, 0, 0),
                EditKind.REPLACE,
                reason=f"footnote {linked} is introduced by the mark that links to it",
                step=self.id,
                replacement=spoken + " ",
            )
        return Edit(
            Span(index, 0, 0),
            EditKind.REPLACE,
            reason="a footnote is introduced",
            step=self.id,
            replacement=wording.footnote_unnamed + " ",
        )

    def _marks(
        self,
        items: Mapping[str, tuple[Page, Item]],
        index: int,
        block: Block,
        labels: Collection[tuple[int, str]],
        found: set[tuple[int, str]],
    ) -> list[tuple[Edit, tuple[int, str]]]:
        """Remove-edits for the footnote marks in one block of running text, each with the
        (page, label) of the note it marks."""
        runs = list(_runs(items, block))
        main = _main_size(run for _, _, run in runs)
        # the runs beside each run on its own line: a rise is measured on the line (#248)
        beside = [
            (line.runs[k - 1] if k else None, line.runs[k + 1] if k + 1 < len(line.runs) else None)
            for _, _, line in _lines(items, block)
            for k in range(len(line.runs))
        ]
        edits = []
        for (page, offset, run), neighbours in zip(runs, beside, strict=True):
            mark = run.text.strip()
            key = (page, _same(mark))
            if not mark or key not in labels or key in found or NOTEREF_TAGS & set(run.tags):
                continue  # a noteref is a linked mark or read as printed (D-423, D-428)
            start = offset + run.text.index(mark)
            end = start + len(mark)
            if (
                (_set_small(run, main) or _raised(run, neighbours, main))
                and (_after_word(block.text[:start]) or _in_interval(block.text[:start]))
                and _not_maths(block.text[end:])
            ):
                found.add(key)
                edits.append(
                    (
                        Edit(
                            Span(index, start, end),
                            EditKind.REMOVE,
                            reason=f"footnote mark {mark} is not read; {_READ_AFTER}",
                            step=self.id,
                        ),
                        key,
                    )
                )
        return edits


# an affiliation mark: digits, commas and note symbols only (white space at the ends aside)
_AFFILIATION_MARK = re.compile(r"\s*[0-9,\u2217*\u2020\u2021\u00a7\u00b6]+\s*")
# a name before the mark: a capitalised word of two letters or more ("Chi", "Ångström")
_NAME_END = re.compile(r"[^\W\d_]{2,}\Z")
# a single raised letter, plain or a modifier letter, may be an affiliation mark (#1372)
_LETTERS = frozenset(
    "abcdefghijklmnopqrstuvwxyz"
    "\u1d43\u1d47\u1d9c\u1d48\u1d49\u1da0\u1d4d\u02b0\u2071\u02b2\u1d4f\u02e1\u1d50"
    "\u207f\u1d52\u1d56\u02b3\u02e2\u1d57\u1d58\u1d5b\u02b7\u02e3\u02b8\u1dbb"
)
# a mark's parts: its numbers, letters and symbols, the commas between them aside
_MARK_PART = re.compile(r"[0-9]+|[^\s,0-9]")
# a title's last word before its note mark, past any closing punctuation ("Taurus?", "DR3")
_TITLE_END = re.compile(r"([^\W_]+)[?!.:;)\]\"'\u201d\u2019\u00bb\u00ab]*\Z")
# after a name: the block's end, white space, a comma, a semicolon or a note mark
_AFTER_NAME = re.compile(r"\Z|[\s,;\u2217*\u2020\u2021\u00a7\u00b6]")
# an affiliation after the mark: a capital, after at most one space ("¹Meta AI", "² Univ")
_AFFILIATION = re.compile(r" ?([^\W\d_]{2,})")
# an affiliation number in the text's own size stands alone between white space ("1 Center")
_NUMBER_TOKEN = re.compile(r"(?<!\S)[0-9]{1,3}(?!\S)")
# the word after it, past the white space, or opening the next paragraph
_CAPITALISED = re.compile(r"\s*([^\W\d_]{2,})")
# a number before a month and a day or year is a date's day ("15 February 2022", "1 Mar.
# 2021"); before a month alone it may be an affiliation's ("2 March Institute", #1501)
_DATE = re.compile(r"\s*([^\W\d_]{2,})\.?,?\s+(?:[0-9]{4}|[0-9]{1,2})(?![0-9])")
# English and German
# fmt: off
_MONTHS = frozenset({
    "January", "February", "March", "April", "May", "June", "July", "August", "September",
    "October", "November", "December", "Januar", "Februar", "März", "Juni", "Juli", "Mai",
    "Oktober", "Dezember", "Jan", "Feb", "Mar", "Apr", "Jun", "Jul", "Aug", "Sep", "Sept",
    "Oct", "Nov", "Dec", "Okt", "Dez", "Mär",
})
# fmt: on
# the chemical elements whose symbol has two letters: a raised number before one is its mass
# number ("⁸⁷Rb", "³He"), not an affiliation's mark (#436, D-57); a symbol
# of one letter ("¹H", "¹⁸F-FDG") is already too short for an affiliation
# fmt: off
ELEMENTS = frozenset({
    "He", "Li", "Be", "Ne", "Na", "Mg", "Al", "Si", "Cl", "Ar", "Ca", "Sc", "Ti",
    "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Ga", "Ge", "As", "Se", "Br", "Kr",
    "Rb", "Sr", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn",
    "Sb", "Te", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd", "Pm", "Sm", "Eu", "Gd",
    "Tb", "Dy", "Ho", "Er", "Tm", "Yb", "Lu", "Hf", "Ta", "Re", "Os", "Ir", "Pt",
    "Au", "Hg", "Tl", "Pb", "Bi", "Po", "At", "Rn", "Fr", "Ra", "Ac", "Th", "Pa",
    "Np", "Pu", "Am", "Cm", "Bk", "Cf", "Es", "Fm", "Md", "No", "Lr", "Rf", "Db",
    "Sg", "Bh", "Hs", "Mt", "Ds", "Rg", "Cn", "Nh", "Fl", "Mc", "Lv", "Ts", "Og",
})
# fmt: on


class AffiliationMarkStep(TextStep):
    """Remove the affiliation marks of a paper's title block (#93)."""

    id = "affiliation-marks"
    languages = (ANY_LANGUAGE,)
    category = Category.FOOTNOTES
    stage = Stage.INLINE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return self.marks(document, found_marks(document, context))

    def marks(
        self, document: Document, footnote_marks: Mapping[int, Collection[tuple[int, int]]]
    ) -> list[Edit]:
        """The removals, given the footnote marks the footnotes step removes."""
        items = document.content.items()
        edits = []
        authors = False  # affiliations follow the authors (#448)
        title_block = list(_title_block(document, items))
        letters = _paired_letters(document, items, title_block, footnote_marks)
        title_notes = _title_notes(document, items, title_block, footnote_marks, letters)
        named: dict[int, list[str]] = {}  # author line -> the marks after names it removed
        for index in title_block:
            block = document.blocks[index]
            # a footnote mark stays with the footnotes step, which introduces its note
            taken = footnote_marks.get(index, [])
            line_starts = {offset for _, offset, _ in _lines(items, block)}
            # a footnote mark after a name (a corresponding author's) shows the author line too
            noted = sorted(
                (start, end)
                for start, end in taken
                if _after_name(block.text, start, end) and (index, start) not in title_notes
            )
            for start, end in _raised_marks(items, block, taken, letters):
                if noted and noted[0][0] < start:
                    authors = True
                mark = block.text[start:end].strip()
                if (index, start) in title_notes:
                    pass  # a title's note mark is no author's, so it opens no author line (#586)
                elif _after_name(block.text, start, end):
                    authors = True
                    named.setdefault(index, []).append(mark)
                elif not (
                    authors and _before_affiliation(block.text, start, end, start in line_starts)
                ):
                    continue
                start, end = removed_span(block.text, start, end)
                edits.append(
                    Edit(
                        Span(index, start, end),
                        EditKind.REMOVE,
                        reason=f'affiliation mark "{mark}" is not read',
                        step=self.id,
                    )
                )
            authors = authors or bool(noted)
        for author_line, marks in named.items():
            following = title_block[title_block.index(author_line) + 1 :]
            numbers = sorted({int(n) for mark in marks for n in re.findall(r"[0-9]+", mark)})
            for index, start, end in _affiliation_numbers(
                document, items, following, numbers, footnote_marks, letters
            ):
                text = document.blocks[index].text
                number = text[start:end]
                start, end = removed_span(text, start, end)
                edits.append(
                    Edit(
                        Span(index, start, end),
                        EditKind.REMOVE,
                        reason=f'affiliation number "{number}" is not read',
                        step=self.id,
                    )
                )
        return edits


def _title_block(document: Document, items: Mapping[str, tuple[Page, Item]]) -> Iterator[int]:
    """The PARAGRAPH blocks of the first page, in reading order, up to its first heading. The
    first page is the page of the first block that has parts."""
    first = None
    for index, block in enumerate(document.blocks):
        if not block.parts:
            continue
        page = items[block.parts[0].item][0].number
        if first is None:
            first = page
        if page != first or block.kind is BlockKind.HEADING:
            return
        if block.kind is BlockKind.PARAGRAPH:
            yield index


def _title_notes(
    document: Document,
    items: Mapping[str, tuple[Page, Item]],
    title_block: list[int],
    footnote_marks: Mapping[int, Collection[tuple[int, int]]],
    letters: Collection[str],
) -> set[tuple[int, int]]:
    """Where the titles' note marks start, as (block, offset): the end mark (`_end_mark`) of
    each title paragraph before the author line (#586, #1372). Paragraphs with no mark after a
    name and no end mark (a subtitle's "¹³CO maps") are passed over. A paragraph whose one
    mark after a name, if any, is its end mark is a title's ("Taurus¹", "Is Taurus?¹", "Gaia
    DR3¹", "Messungen gemessen¹") unless it is the author line: its mark comes back before an
    affiliation ahead of the next paragraph with such a mark ("Jane Roe¹" before "¹AI Lab" or
    "1 AI Lab"; a title's note is no affiliation), or no later paragraph holds such a mark and
    it is not the title block's first paragraph ("Jane Roe³" after two titles), or a later
    paragraph holds no mark at all, as an author line whose authors carry no marks does. The
    first paragraph with any other mark after a name is the author line too."""
    shapes = []  # per paragraph: its marks after a name and its end mark
    unmarked = []  # per paragraph: it holds no mark at all
    for index in title_block:
        block = document.blocks[index]
        taken = footnote_marks.get(index, [])
        shapes.append(
            (
                _named_marks(block, items, taken, letters),
                _end_mark(block, items, taken, letters),
            )
        )
        unmarked.append(not taken and next(_raised_marks(items, block, taken), None) is None)
    notes: set[tuple[int, int]] = set()
    for position, (named, end_mark) in enumerate(shapes):
        if not named and end_mark is None:
            continue
        if end_mark is None or any(mark != end_mark for mark in named):
            break
        later = next(
            (p for p in range(position + 1, len(shapes)) if shapes[p][0] or shapes[p][1]), None
        )
        if later is None and (position or not any(unmarked[1:])):
            break
        text = document.blocks[title_block[position]].text
        between = title_block[position + 1 : later]
        if _comes_back(document, items, text[slice(*end_mark)], between, footnote_marks, letters):
            break
        notes.add((title_block[position], end_mark[0]))
    return notes


def _end_mark(
    block: Block,
    items: Mapping[str, tuple[Page, Item]],
    taken: Collection[tuple[int, int]],
    letters: Collection[str],
) -> tuple[int, int] | None:
    """The block's last mark, raised or a footnote mark, when it ends the block glued to a
    word, or to punctuation other than a full stop after one, as a title's note mark is: a
    capitalised word of two letters or more ("Taurus¹", "Is Taurus?¹"), a lower-case one of
    three or more ("Messungen gemessen¹"), or a word of letters and digits ("Gaia DR3¹"),
    that is no unit symbol, and no other mark in the block stands as a note's, glued before
    white space ("before.¹ It"). A raised figure after a sentence ("small.¹"), a bare number
    ("10⁶"), a variable ("x²", "mc²") or a unit ("cm²") is no title's note mark (D-57)."""
    text = block.text
    marks = sorted([*taken, *_raised_marks(items, block, taken, letters)])
    if not marks:
        return None
    start, end = marks[-1]
    if text[end:].strip() or not text[start - 1 : start].strip() or text[start - 1] == ".":
        return None
    if any(text[s - 1 : s].strip() and _AFTER_NAME.match(text, e) for s, e in marks[:-1]):
        return None
    word = _TITLE_END.search(text, 0, start)
    if word is None or word[1] in _unit_symbols() or not any(c.isalpha() for c in word[1]):
        return None
    name = word[1]
    if name.isalpha() and len(name) < (2 if name[0].isupper() else 3):
        return None
    return start, end


def _comes_back(
    document: Document,
    items: Mapping[str, tuple[Page, Item]],
    mark: str,
    between: list[int],
    footnote_marks: Mapping[int, Collection[tuple[int, int]]],
    letters: Collection[str],
) -> bool:
    """A part of the mark opens a paragraph of `between` before an affiliation, raised
    ("¹AI Lab", "¹,²" after "Roe¹˒²" too), or in the text's own size: a symbol before a
    capitalised word ("* Corresponding author"), or a number opening the first paragraph ("1 AI
    Lab", #431). Then the mark is an author's."""
    parts = _mark_parts(mark)
    for position, index in enumerate(between):
        block = document.blocks[index]
        taken = footnote_marks.get(index, [])
        for start, end in _raised_marks(items, block, taken, letters):
            if (
                not block.text[:start].strip()
                and parts & _mark_parts(block.text[start:end])
                and _before_affiliation(block.text, start, end, True)
            ):
                return True
        text = _same(block.text.lstrip())
        word = _CAPITALISED.match(text, 1)
        if text[:1] in parts and not text[:1].isalnum() and word and word[1][0].isupper():
            return True
        if position == 0:
            number = _NUMBER_TOKEN.match(block.text, len(block.text) - len(block.text.lstrip()))
            opening = document.blocks[between[1]].text if len(between) > 1 else ""
            if number and number[0] in parts and _stands(block.text, number.end(), opening):
                return True
    return False


def _mark_parts(mark: str) -> set[str]:
    """A mark's numbers and symbols, each on its own ("1,2" is "1" and "2")."""
    return set(_MARK_PART.findall(_same(mark)))


def _paired_letters(
    document: Document,
    items: Mapping[str, tuple[Page, Item]],
    title_block: list[int],
    footnote_marks: Mapping[int, Collection[tuple[int, int]]],
) -> frozenset[str]:
    """The single raised letters ("a", "ᵃ") that are affiliation marks: each both ends a name
    and opens an affiliation in the title block ("Jane Roeᵃ", "ᵃAI Lab", #1372). Any other
    raised letter is read as printed (D-57)."""
    after_names: set[str] = set()
    before_affiliations: set[str] = set()
    for index in title_block:
        block = document.blocks[index]
        line_starts = {offset for _, offset, _ in _lines(items, block)}
        taken = footnote_marks.get(index, [])
        for start, end in _raised_marks(items, block, taken, _LETTERS):
            letter = block.text[start:end].strip()
            if letter not in _LETTERS:
                continue
            if _after_name(block.text, start, end):
                after_names.add(letter)
            if _before_affiliation(block.text, start, end, start in line_starts):
                before_affiliations.add(letter)
    return frozenset(after_names & before_affiliations)


def _named_marks(
    block: Block,
    items: Mapping[str, tuple[Page, Item]],
    taken: Collection[tuple[int, int]],
    letters: Collection[str] = (),
) -> list[tuple[int, int]]:
    """The block's marks after a name, raised ones and footnote marks, in text order."""
    raised = list(_raised_marks(items, block, taken, letters))
    return sorted(
        (start, end) for start, end in [*taken, *raised] if _after_name(block.text, start, end)
    )


def _raised_marks(
    items: Mapping[str, tuple[Page, Item]],
    block: Block,
    taken: Collection[tuple[int, int]],
    letters: Collection[str] = (),
) -> Iterator[tuple[int, int]]:
    """Where the block holds a run (or runs side by side) of mark characters set small and
    raised: tagged `sup`, or smaller than the block's main size and RISE em above a run in
    the main size on its line. A run of one of the `letters` alone counts as one too. A run
    that overlaps a `taken` span is no such run."""
    lines = list(_lines(items, block))
    main = _main_size(run for _, _, line in lines for run in line.runs)
    open_mark: tuple[int, int] | None = None
    for _, offset, line in lines:
        for run in line.runs:
            end = offset + len(run.text)
            if (
                (_AFFILIATION_MARK.fullmatch(run.text) or run.text.strip() in letters)
                and _set_small(run, main)
                and _superscript(run, line, main)
                and not any(s < end and offset < e for s, e in taken)
            ):
                if open_mark and open_mark[1] == offset:
                    open_mark = (open_mark[0], end)
                else:
                    if open_mark:
                        yield open_mark
                    open_mark = (offset, end)
            offset = end
    if open_mark:
        yield open_mark


def raised_numbers(document: Document) -> dict[int, list[tuple[int, int]]]:
    """Where each block holds a run of one to three digits set small and raised (tagged
    `sup`, or the size and rise `_raised_marks` asks for), by block: the mass number of an
    isotope, such as the "40" of "⁴⁰K" (#449)."""
    items = document.content.items()
    found: dict[int, list[tuple[int, int]]] = {}
    for index, block in enumerate(document.blocks):
        lines = list(_lines(items, block))
        main = _main_size(run for _, _, line in lines for run in line.runs)
        for _, offset, line in lines:
            for run in line.runs:
                end = offset + len(run.text)
                if (
                    _MASS_NUMBER.fullmatch(run.text)
                    and _set_small(run, main)
                    and _superscript(run, line, main)
                ):
                    found.setdefault(index, []).append((offset, end))
                offset = end
    return found


def raised_exponents(document: Document) -> dict[int, list[tuple[int, int]]]:
    """Where each block holds an exponent whose raise only its runs show, by block: a run (or
    runs side by side) set small and raised, as `raised_numbers` asks, of one to three digits
    glued after a digit ("10" and a raised "4", "10⁴", #576), a superscript one too, whose
    exponent it goes on with ("10¹" and a raised "12" is "10¹¹²", #1897), or of a sign and one
    to three digits glued after a digit, a letter, ")" or "]" ("(I - P)" and a raised "-1",
    #589), or of digits that are a power of a letter, a bracket or bars ("x" and a raised "2",
    #3060).
    A raised run after a space or a word's first letter is no exponent: a mass number ("⁴⁰K",
    #449) or a footnote mark."""
    items = document.content.items()
    found: dict[int, list[tuple[int, int]]] = {}
    for index, block in enumerate(document.blocks):
        text = block.text
        lines = list(_lines(items, block))
        main = _main_size(run for _, _, line in lines for run in line.runs)
        spans: list[tuple[int, int]] = []
        for _, offset, line in lines:
            for run in line.runs:
                end = offset + len(run.text)
                if run.text and _set_small(run, main) and _superscript(run, line, main):
                    if spans and spans[-1][1] == offset:
                        spans[-1] = (spans[-1][0], end)  # "-" and "1" as runs side by side
                    else:
                        spans.append((offset, end))
                offset = end
        for start, end in spans:
            before = text[start - 1 : start]
            if (_EXPONENT.fullmatch(text, start, end) and before.isdigit()) or (
                (
                    _SIGNED_EXPONENT.fullmatch(text, start, end)
                    and (before.isalnum() or before in (")", "]"))
                )
                or is_power(text, start, end)
            ):
                found.setdefault(index, []).append((start, end))
    return found


def as_superscripts(text: str, spans: Iterable[tuple[int, int]]) -> str:
    """The text with each span written in superscript characters ("4" as "⁴", "-1" as "⁻¹"),
    one for one, so every offset stays where it is."""
    chars = list(text)
    for start, end in spans:
        chars[start:end] = text[start:end].translate(_SUPERSCRIPT)
    return "".join(chars)


def _superscript(run: TextRun, line: TextLine, main: float) -> bool:
    """Raised: tagged `sup`, or its box ends RISE em or more above the box of a run in the
    main size on the same line."""
    if "sup" in run.tags:
        return True
    if run.box is None or main <= 0:
        return False
    return any(
        other.box is not None
        and not _set_small(other, main)
        and run.box.y1 <= other.box.y1 - RISE * main
        for other in line.runs
    )


def _after_name(text: str, start: int, end: int) -> bool:
    """The mark stands after a name ("Chi¹˒² Wasi", "Biggs ¹, Matthew", "Ahmad³*")."""
    before = text[:start]
    if before.endswith(","):  # "Roe,¹ Ann Lee,²": the comma set before the mark (REVTeX)
        before = before[:-1]
    word = _NAME_END.search(before.rstrip())
    return bool(word and word[0][0].isupper() and _AFTER_NAME.match(text, end))


def _before_affiliation(text: str, start: int, end: int, line_start: bool) -> bool:
    """The mark stands before an affiliation: at the block's or a line's start, or after a
    comma or semicolon, and before a capitalised word of two letters or more ("¹Meta AI",
    "², University", "²Österreichische Akademie", "¹AI Lab") that is no element symbol. So
    "x²", "N³", "size³ + 1", "small.¹", a "⁵ is first" and the mass numbers of "¹H NMR of
    ¹³C", "¹⁸F-FDG" and "⁸⁷Rb" stay (D-57). `AffiliationMarkStep` asks this only after the
    author line (#448)."""
    kept = text[:start].rstrip()
    at_start = not kept or line_start or kept[-1] in ",;"
    affiliation = _AFFILIATION.match(text, end)
    if not at_start or affiliation is None or affiliation[1] in ELEMENTS:
        return False
    return affiliation[1][0].isupper()


def _affiliation_numbers(
    document: Document,
    items: Mapping[str, tuple[Page, Item]],
    following: list[int],
    numbers: list[int],
    footnote_marks: Mapping[int, Collection[tuple[int, int]]],
    letters: Collection[str],
) -> list[tuple[int, int, int]]:
    """Where the affiliation numbers set in the text's own size stand, as (block, start, end),
    in the title-block paragraphs `following` an author line whose marks hold `numbers`
    (#431): the first opens the first paragraph, and each stands alone before a capitalised
    word, or at a paragraph's end before a paragraph that opens with one ("Australia 3" and
    "ELEKTA Pty Ltd"). None unless every number is found, in order, each paragraph holding
    one, and no other number stands so, nor any raised or footnote mark, up to the list's
    end (`_list_ends`): a number the author line does not vouch for is read, as a number in
    a sentence is (D-57)."""
    found: list[tuple[int, int, int]] = []
    wanted = iter(numbers)
    number = next(wanted, None)
    texts = [document.blocks[index].text for index in following]
    for position, index in enumerate(following):
        text = texts[position]
        opening = texts[position + 1] if position + 1 < len(texts) else ""
        taken = footnote_marks.get(index, [])
        marks = [*taken, *_raised_marks(items, document.blocks[index], taken, letters)]
        here = 0
        for token in _NUMBER_TOKEN.finditer(text):
            start, end = token.span()
            if any(s < end and start < e for s, e in marks):
                return []
            if not _stands(text, end, opening):
                continue
            if int(token[0]) != number or (not found and text[:start].strip()):
                return []
            found.append((index, start, end))
            here += 1
            number = next(wanted, None)
            if number is None:
                return found if _list_ends(texts[position:], end, set(numbers)) else []
        if not here:
            return []
    return []


def _word_after(text: str, end: int, opening: str) -> str | None:
    """The capitalised word after the number ending at `end`, or opening the next paragraph
    (`opening`) when the number ends its own; None when no such word follows."""
    word = _CAPITALISED.match(text, end)
    if word is None and not text[end:].strip():
        word = _CAPITALISED.match(opening)
    return word[1] if word is not None and word[1][0].isupper() else None


def _stands(text: str, end: int, opening: str) -> bool:
    """The number ending at `end` stands as an affiliation's: before a capitalised word, or
    at the paragraph's end before a paragraph (`opening`) that opens with one."""
    return _word_after(text, end, opening) is not None


def _list_ends(texts: list[str], end: int, numbers: Collection[int]) -> bool:
    """No number of the marks stands as an affiliation's anywhere after the list's last one,
    which ends at `end` in `texts[0]`, up to the title block's end: before a capitalised
    word, whatever comes before it, as the real affiliation number does when a building or
    house number ("Building 2 Example Street") was taken for it, after a full stop, a
    postcode, a bracket or a lower-case word as much as after a comma (#1501). Then the list
    may not be the one the author line vouches for, and every number is read. Only a date's
    day ("2 March 2020") does not count."""
    for position, text in enumerate(texts):
        opening = texts[position + 1] if position + 1 < len(texts) else ""
        for token in _NUMBER_TOKEN.finditer(text, end if position == 0 else 0):
            if int(token[0]) not in numbers:
                continue
            if _word_after(text, token.end(), opening) is None:
                continue
            if not _a_day(text, token.end(), opening):
                return False
    return True


def _a_day(text: str, end: int, opening: str) -> bool:
    """The number ending at `end` is a date's day: a month and a day or year follow it, in
    its paragraph or, when it ends its paragraph, opening the next (`opening`)."""
    date = _DATE.match(text, end) if text[end:].strip() else _DATE.match(opening)
    return date is not None and date[1] in _MONTHS


class FootnotePlaceStep(TextStep):
    """Read each footnote right after the sentence that holds its mark (#213, D-558).

    The marks are the ones `FootnoteStep` leaves out; a note marked more than once (D-421)
    goes to its first mark. Only marks in running text move a note (`MARKED_KINDS`): a mark
    inside another note leaves its note where it is printed, so moves never chain. The
    sentence end comes from the utterance cutter's own rule (`sentence_end`), with the
    block's marks read as left out; when the sentence runs to the end of the block the note
    goes after the block. A note whose mark is not found stays where it is printed.
    """

    id = "footnote-places"
    languages = ("en", "de")
    category = Category.FOOTNOTES
    stage = Stage.MOVE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        _, pairs = FootnoteStep().marked(document, context)
        # block -> its marks, and the superscript citations, which a second run no longer
        # sees either (#100)
        removed: dict[int, list[tuple[int, int]]] = {
            index: list(spans) for index, spans in superscript_citations(document, context).items()
        }
        first: dict[int, Span] = {}  # note block -> its first mark in running text
        for edit, note in pairs:
            span = edit.span
            removed.setdefault(span.block, []).append((span.start, span.end))
            if document.blocks[span.block].kind not in MARKED_KINDS:  # not in a note
                continue
            if note not in first or (span.block, span.start) < (
                first[note].block,
                first[note].start,
            ):
                first[note] = span
        edits = []
        for note, mark in sorted(first.items()):
            block = document.blocks[note]
            if not block.text:
                continue
            text = document.blocks[mark.block].text
            at = sentence_end(text, mark.end, removed[mark.block], context.language)
            edits.append(
                Edit(
                    Span(note, 0, len(block.text)),
                    EditKind.MOVE,
                    reason=f"{_name(block)} is read after the sentence that holds its mark",
                    step=self.id,
                    to=Span(mark.block, at, at),
                )
            )
        return edits


def _noteref_link(run: TextRun) -> str | None:
    """The item a noteref run links to; None for any other run (a back-link tagged as a
    noteref too is a back-link)."""
    tags = set(run.tags)
    if not NOTEREF_TAGS & tags or BACKLINK_TAGS & tags:
        return None
    return next((tag[len(_LINK) :] for tag in run.tags if tag.startswith(_LINK)), None)


def _printed_end(
    text: str, label: str, lead: int, removed: Iterable[Span], *, bounded: bool = False
) -> int | None:
    """Where a note's printed mark ends, a "." or ")" after it included ("1. Text"); None
    if the note does not start with its label, or a removed span lies in it. A `bounded`
    mark also ends its word: a digit mark is not followed by a digit or a decimal, a letter
    mark not by a letter ("1998" and "1.5" do not start with the mark "1", #2333)."""
    if not label or not text.startswith(label, lead):
        return None
    end = lead + len(label)
    if bounded and _runs_on(label[-1], text[end : end + 2]):
        return None
    if text[end : end + 1] in (".", ")") and not text[end + 1 : end + 2].strip():
        end += 1  # a note printed "1. Text" or "1) Text": the "." or ")" goes too
    if any(span.start < end and lead < span.end for span in removed):
        return None
    return end


def _runs_on(last: str, after: str) -> bool:
    """A mark's last character goes on in the text `after` it: a digit into a digit or a
    decimal ("1.5", "1,5"), a letter into a letter."""
    if last.isdigit():
        return after[:1].isdigit() or (after[:1] in (".", ",") and after[1:2].isdigit())
    return last.isalpha() and after[:1].isalpha()


def note_number(label: str, linked: str | None = None) -> str:
    """The number or letters a note is named by: its printed label, or, for a note without
    one, the first mark that links to it (D-425), the brackets around that left out
    (D-422); "" for a symbol no voice reads ("*", D-144) and for a note with neither."""
    mark = label
    if not label and linked is not None:
        inner = _BRACKETED.fullmatch(linked)
        mark = next(g for g in inner.groups() if g is not None) if inner else linked
    return mark if _SPOKEN_MARK.fullmatch(mark) else ""


def _hint_wording(context: StepContext) -> Wording | None:
    """The wording a note is introduced in: the language's, or the job's own hint; None for
    an empty hint, which speaks none (#2333, spec decision 18)."""
    if context.footnote_hint == "":
        return None
    return with_footnote_hint(wording_for(context.language), context.footnote_hint)


def _without(text: str, removed: Iterable[Span], start: int) -> str:
    """The text from `start` on as it reads with the removed spans taken out."""
    kept, position = [], start
    for span in sorted(removed, key=lambda span: span.start):
        if span.end <= position:
            continue
        kept.append(text[position : max(position, span.start)])
        position = max(position, span.end)
    kept.append(text[position:])
    return "".join(kept)


def _lead(text: str, removed: Iterable[Span]) -> int:
    """Where a note's text starts: its first character that is not white space and not in
    a removed span; len(text) if there is none."""
    spans = sorted((span.start, span.end) for span in removed)
    position, next_span = 0, 0
    while position < len(text):
        while next_span < len(spans) and spans[next_span][1] <= position:
            next_span += 1
        if next_span < len(spans) and spans[next_span][0] <= position:
            position = spans[next_span][1]
        elif text[position].isspace():
            position += 1
        else:
            return position
    return len(text)


def _name(block: Block) -> str:
    return f"footnote {block.label}" if block.label else "a footnote"


def _lines(
    items: Mapping[str, tuple[Page, Item]], block: Block
) -> Iterator[tuple[int, int, TextLine]]:
    """Each text line of the block with its page and where its text starts in the block.

    A line whose text is not where its part says (it never should be) is skipped, so a span
    never points at other text.
    """
    for part in block.parts:
        page, item = items[part.item]
        if not isinstance(item, TextLine):
            continue
        if block.text[part.start : part.start + len(item.text)] != item.text:
            continue
        yield page.number, part.start, item


def _runs(
    items: Mapping[str, tuple[Page, Item]], block: Block
) -> Iterator[tuple[int, int, TextRun]]:
    """Each run of the block's lines with its page and where its text starts in the block."""
    for page, offset, line in _lines(items, block):
        for run in line.runs:
            yield page, offset, run
            offset += len(run.text)


def _main_size(runs: Iterable[TextRun]) -> float:
    """The size most of the letters have; 0 when the source gives no sizes."""
    letters: Counter[float] = Counter()
    for run in runs:
        letters[run.size] += len(run.text.strip())
    return letters.most_common(1)[0][0] if letters else 0.0


def _set_small(run: TextRun, main: float) -> bool:
    """A superscript: tagged so by the source, or set smaller than the block's text."""
    return "sup" in run.tags or (0 < run.size < (1 - SMALLER) * main)


def _raised(run: TextRun, neighbours: Iterable[TextRun | None], main: float) -> bool:
    """A superior figure set in the text's own size: its box ends RISE em or more above the
    box of the run before or after it in the same text line (#212, D-519). The rise is
    measured only against a neighbour in the text's size, not one set small: a subscript
    would make the normal run beside it look raised (#248)."""
    if run.box is None or main <= 0:
        return False
    return any(
        other is not None
        and other.box is not None
        and not _set_small(other, main)
        and other.box.y0 < run.box.y1  # the two still share a band of the line
        and run.box.y1 <= other.box.y1 - RISE * main
        for other in neighbours
    )


def hint_spans(document: Document, context: StepContext) -> dict[int, list[tuple[int, int]]]:
    """Where a note already starts with its footnote hint (`_introduced`): (start, end) in
    its text, the hint's last full stop left out. A second run sees there the hint a first
    run spoke, as words the job chose, and the runner keeps every other step's edits out of
    them (#2332): "Anm. 1." is not read "Anmerkung 1." then, nor "Note 1 m" "Note 1 metre".
    None while the Footnotes category is off, the language has no hint or the job's hint is
    empty (#2333): no hint is spoken.
    """
    if Category.FOOTNOTES in context.switched_off or not FootnoteStep().handles(context.language):
        return {}
    wording = _hint_wording(context)
    if wording is None:
        return {}
    pattern = _introduced(wording)
    found = {}
    for index, block in enumerate(document.blocks):
        if block.kind is BlockKind.FOOTNOTE:
            text = block.text
            hint = pattern.match(text, len(text) - len(text.lstrip()))
            if hint is not None and hint.end() > hint.start():
                found[index] = [hint.span()]
    return found


def _introduced(wording: Wording) -> re.Pattern[str]:
    """A note that already starts with its introduction: the hint without a mark
    ("Footnote", "Fußnote", "Note:") or with one that can be read ("Note1.", "1. Note", the
    job's own hint of #2332), each without its last full stop. A word at the end must end
    there: "Footnotes" starts no introduction."""
    # the form with a mark first: a match is then the whole hint, as `hint_spans` needs it
    forms = [wording.footnote.split("{}", 1), [wording.footnote_unnamed]]
    patterns = []
    for parts in forms:  # the words around where a mark stands, if one does
        parts[-1] = parts[-1].removesuffix(".")
        if not "".join(parts).strip():
            continue
        pattern = _SPOKEN_MARK.pattern.join(re.escape(part) for part in parts)
        patterns.append(pattern + (r"\b" if parts[-1][-1:].isalnum() else ""))
    return re.compile("|".join(f"(?:{pattern})" for pattern in patterns))


def _same(mark: str) -> str:
    """A mark as it is compared: an asterisk printed "*" in the text marks the note that
    layout labels with the asterisk operator (U+2217)."""
    return mark.replace("*", "\u2217")


def _after_word(before: str) -> bool:
    """True if the text before a mark ends in a word or closing punctuation, not in a
    one-letter variable or a maths sign ("N", "|N |")."""
    words = before.split()
    if not words:
        return False
    last = words[-1]
    return last[-1] in _CLOSING or _WORD_END.search(last) is not None


def _in_interval(before: str) -> bool:
    """True if a mark stands inside the bracket of a confidence interval, after a bound
    ("CI [1¹, 2]", "KI [1; 2¹]"): there it is no exponent, so it is a mark wherever it
    stands in the interval (#1493)."""
    return _IN_INTERVAL.search(before[-_INTERVAL_LOOK:]) is not None


def _not_maths(after: str) -> bool:
    """True unless a maths operator follows the mark (the "3" of "N3 + 1")."""
    rest = after.lstrip()
    return not rest or rest[0] not in _OPERATORS
