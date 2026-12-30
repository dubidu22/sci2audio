"""Abbreviations read in full (TP-08, D-227 to D-235).

The voice reads "Dr.", "vs.", "No. 5", "etc." and "et al." right, and spells or clips the
rest ("e.g." as "E G", "Fig." as "fig", "Approx." as "approx"). This step proposes one
`replace` edit per abbreviation in `data/<language>/abbreviations.toml`, where its entry
says it is meant:

- "anything": anywhere, as a word of its own ("e.g.", "approx.");
- "number": before a number ("ca. 1900");
- "label": before a label: a digit, "(" or "[", or a capital letter or Roman numeral standing
  alone ("Fig. 2a", "Eq. (8)", "Eq. [3]", "App. B", "Sec. III");
- "word": before a capitalised word or a label ("Suppl. Fig. 3").

The reading's first letter follows the printed one ("E.g." reads "For example", "fig. 2"
"figure 2", "FIG. 3" "Figure 3"); a form glued to what follows gets a space ("eq.(1)" reads
"equation (1)"). An entry marked `exact_case` is found only as printed and read as listed:
German "S. 12" is "Seite 12" and "s." is "siehe" (#113). A form starting with a lone letter
and its full stop is read only as a word of its own, never glued after another lone letter
and full stop ("a.s." stays as printed; "n.s." is an entry of its own, #1343). An entry with
`before_year` is read so before a year, bracketed or not, after a name: "Müller u. a.
(2019)" is "Müller und andere", any other "u. a." "unter anderem". In a language other than
English a capital after an abbreviation is any upper-case letter ("Dr. Özdemir"). An
abbreviation that can end a sentence and stands at the end of the block or before a capital
letter keeps its full stop as printed, so the sentence still ends there (D-234). Furniture and
placeholder blocks are claimed whole by other steps and skipped.

An abbreviation right before a link or a citation that its step removes is judged before
what follows the removal, as a second run reads it: "Kap. https://x.org/a (ebd.)" is
"Kapitel (ebenda)" (#253), "S. [12] 2021" is "Seite 2021" (#405). The removed citation's
bracket is no label then: "Eq. (Smith, 2019) / Table" keeps "Eq." as printed (#2000).
An abbreviation read only after a number ("f." after a page number, "Hs." after a
sentence's, "S." as "Satz" after a paragraph's) is judged the same way on what stands before
it once the citations removed there are gone: "S. (Müller, 2019) 12 f." is "Seite 12
folgende" (#1710).
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import replace
from functools import cache

from sci2audio.core import BlockKind, Document, Edit, EditKind, SourceFormat, Span
from sci2audio.textprep.boxes import boxes
from sci2audio.textprep.declension import declined
from sci2audio.textprep.inline_maths import inline_maths
from sci2audio.textprep.links import find_links
from sci2audio.textprep.months import month_readings
from sci2audio.textprep.notation import SEE_CHAIN_DE
from sci2audio.textprep.plain_maths import plain_maths
from sci2audio.textprep.readings import Reading, Unread, second_run, unread_in
from sci2audio.textprep.short_forms import certain_forms, short_forms
from sci2audio.textprep.steps import Category, Stage, StepContext, TextStep
from sci2audio.textprep.verses import verses
from sci2audio.textprep.wordlists import Abbreviation, abbreviations, opens_sentence

# what may follow an abbreviation read only before a label, a number or a word
_SPACE = r"[^\S\r]{0,2}"
_LABEL = re.compile(_SPACE + r"(?:\d|[(\[]+\w|[A-Z](?![a-z]|\.[A-Za-z]))")
_NUMBER = re.compile(_SPACE + r"\d")
_WORD = re.compile(r"[^\S\r]{1,2}(?:[A-Z]|\d)")
# a date: a day and its full stop, then a month's number or German name ("v. 12.03.2015")
_DATE = re.compile(
    _SPACE + r"(?:[1-9]|[012]\d|3[01])\.\s?(?:(?:0?[1-9]|1[0-2])\.|(?:Januar|Februar|März"
    r"|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember)\b)"
)
# a law's paragraph or article: "i. S. d. § 3", "i. S. d. Art. 4" (#264)
_LAW = re.compile(_SPACE + r"(?:§(?!\s?§)|Art\.|Abs\.)")
_FOLLOWS = {"label": _LABEL, "number": _NUMBER, "word": _WORD, "date": _DATE, "law": _LAW}
# a sentence after the full stop: white space, maybe an opening quote or bracket, a capital
_NEXT_SENTENCE = re.compile(r"\s+[\"'(\[\u201c\u2018]?[A-Z]")
# German: a capital is any upper-case letter ("Dr. Özdemir", "usw. Über"; #228);
# English keeps [A-Z] as it was
_UPPER = "".join(c for c in map(chr, range(0x250)) if c.isupper())
_LOWER = "".join(c for c in map(chr, range(0x250)) if c.islower())
# and a number may start with its decimal point (".45"), which the numbers step reads "0 Komma
# 4 5" in the same run (#130)
_FOLLOWS_ANY_CAPITAL = {
    "label": re.compile(
        _SPACE + rf"(?:\.?\d|[(\[]+\w|[{_UPPER}](?![{_LOWER}]|\.[{_UPPER}{_LOWER}]))"
    ),
    "number": re.compile(_SPACE + r"\.?\d"),
    "word": re.compile(rf"[^\S\r]{{1,2}}(?:[{_UPPER}]|\.?\d)"),
    "date": _DATE,
    "law": _LAW,
}
# ... maybe after a closing quote: "Er schrieb „usw.“ Dann" ends a sentence at the quote, as
# the cutter ends it there (#315), so the full stop stays (#342); double and single quotes.
# The low single quote opens the next sentence as „ does, there too (#1314)
_CLOSING_QUOTES = ("\u201c", "\u00bb", "\u00ab", "\u203a", "\u2039", "\u2018")
_NEXT_SENTENCE_ANY_CAPITAL = re.compile(
    rf"[\u201c\u00bb\u00ab\u203a\u2039\u2018]?\s+"
    rf"[\"'(\[\u201c\u2018\u201e\u201a\u00bb\u203a]?[{_UPPER}]"
)
# German chains left as printed whole: "s. u. a.", and "s. a." at the end of a block, which
# may be "sine anno" (#2268)
_KEPT_DE = re.compile(SEE_CHAIN_DE + r"|s\.\sa\.\s*\Z")
# the word right before an abbreviation: "before_year" is read only after a name
_NAME_BEFORE = re.compile(r"([^\W\d_])[^\W\d_]*[.,]?\s+\Z")
# a year after an abbreviation, maybe in brackets or after a comma: "u. a. (2019)", "u. a., 2019"
_YEAR_AFTER = re.compile(
    r"\s*(?:\(\s*|,\s*)?(?:1[5-9]|20)\d\d(?!\d)"
    r"|\s?\((?:im\sDruck|in\sDruck|i\.\s?Dr\.|im\sErscheinen|in\sVorb\w*\.?|eingereicht)\)"  # #3096
)


class AbbreviationStep(TextStep):
    """Read the abbreviations of the language's list in full."""

    id = "abbreviations"
    languages = ("en", "de")
    category = Category.ABBREVIATIONS
    stage = Stage.INLINE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        if not abbreviations(context.language):
            return []
        edits = []
        run = second_run(self.id, document, context)
        # a page pair goes as a citation where the document cites two editions (D-812)
        editions = run.editions
        markdown = document.content.source.format is SourceFormat.MARKDOWN
        for view in run.blocks_with_powers():
            block = view.block
            edits += view.edits(
                lambda read, index=view.index, block=block: _found(
                    index,
                    read,
                    context.language,
                    block.kind,
                    block.label,
                    editions=editions,
                    tasks=markdown and block.kind is BlockKind.LIST_ITEM,
                )
            )
        return edits

    def _edits(
        self,
        index: int,
        text: str,
        pattern: re.Pattern[str],
        by_form: dict[str, tuple[Abbreviation, ...]],
        any_capital: bool = False,
        removals: _Removals | None = None,
        kept: re.Pattern[str] | None = None,
        language: str = "",
    ) -> Iterator[Edit]:
        kept_to = 0
        for match in pattern.finditer(text):
            if kept is not None and (chain := kept.match(text, match.start())) is not None:
                kept_to = max(kept_to, chain.end())
            if match.start() < kept_to:
                continue
            printed = match.group()
            if _in_dotted_chain(text, match.start(), printed):
                continue
            if printed == "s." and _RATE_BEFORE.search(text, 0, match.start()):
                continue  # "12 rad/s.": seconds, no "siehe" (#2958)
            entry = next(
                (
                    entry
                    for entry in by_form[_key(printed)]
                    if _case_fits(printed, entry)
                    and (
                        not entry.after_page
                        or _stands_after(_PAGE_BEFORE, text, match.start(), removals)
                    )
                    and (
                        not entry.after_number
                        or _NUMBER_BEFORE.search(text, max(0, match.start() - 2), match.start())
                    )
                    and (
                        not entry.after_sentence
                        or _stands_after(_SENTENCE_BEFORE, text, match.start(), removals)
                    )
                    and _fits_where_read(text, match.end(), entry, any_capital, removals)
                ),
                None,
            )
            if entry is None:
                continue
            start, end = match.span()
            reads = entry.reads
            if entry.before_year and _YEAR_AFTER.match(text, end) and _after_name(text, start):
                reads = entry.before_year
            if entry.after_paragraph and (
                _stands_after(_PARAGRAPH_BEFORE, text, start, removals)
                or _HALF_SENTENCE_AFTER.match(text, end)
            ):
                reads = entry.after_paragraph
            opener = entry.ends_before_opener and (
                not text[end:].strip() or opens_sentence(text, end, language)
            )
            if entry.declined and not opener:
                reads = declined(reads, text, start, end)
            if not entry.exact_case:
                reads = _cased(reads, printed)
            if opener or (
                entry.can_end_sentence
                and _ends_sentence(text, end, any_capital)
                and not (entry.inside_citation and _citation_goes_on(text, end, by_form))
            ):
                end -= 1  # the full stop stays and still ends the sentence
            elif end < len(text) and (text[end].isalnum() or text[end] in "(["):
                reads += " "  # glued: "eq.(1)", "Fig.4", "App.B"
            shown = " ".join(printed.split())
            yield Edit(
                Span(index, start, end),
                EditKind.REPLACE,
                reason=f'abbreviation "{shown}" read as "{reads.strip()}"',
                step=self.id,
                replacement=reads,
            )


def find_readings(text: str, language: str) -> list[Reading]:
    """The step's readings in `text`, one per edit it makes there, in text order: the rules
    the step's edits and every other step's questions both come from (#1112). The text is
    read as a paragraph's, past what the links step and the citations step remove from it."""
    return [
        Reading(e.span.start, e.span.end, e.replacement or "", AbbreviationStep.category)
        for e in _found(0, text, language, BlockKind.PARAGRAPH, "")
    ]


def find_readings_before_citations(text: str, language: str) -> list[Reading]:
    """`find_readings` with every citation still in the text: what the citations step's
    rules and the statistics step's, which those rules ask, hear of this step. Where
    citations go is decided with these readings (whether a full stop before one is an
    abbreviation's, #227), so they cannot wait for that decision (#405)."""
    return [
        Reading(e.span.start, e.span.end, e.replacement or "", AbbreviationStep.category)
        for e in _found(0, text, language, BlockKind.PARAGRAPH, "", past_citations=False)
    ]


def find_readings_before_links(text: str, language: str) -> list[Reading]:
    """`find_readings` with every link and citation still in the text: what the links step
    hears of this step, whether an abbreviation before a link reads its full stop ("Fig.
    https://x.org." as "Figure", #258). This step's own readings ask where the links step
    removes text, so the links step's rules cannot ask those back (#1116); where citations
    go is asked of the links step's removals in turn."""
    return [
        Reading(e.span.start, e.span.end, e.replacement or "", AbbreviationStep.category)
        for e in _found(0, text, language, BlockKind.PARAGRAPH, "", past_links=False)
    ]


def _found(
    index: int,
    text: str,
    language: str,
    kind: BlockKind,
    label: str,
    *,
    past_citations: bool = True,
    past_links: bool = True,
    editions: bool = False,
    tasks: bool = False,
) -> Iterable[Edit]:
    """The step's one finder: its edits in one block's text. Without `past_links` no
    removal is looked past, the citations' included; `editions` is the document's edition
    signal, which only the step knows (#2094); `tasks` is true for a Markdown list's item."""
    entries = abbreviations(language)
    if not entries:
        return ()
    pattern, by_form = _compiled(entries)
    base = language.split("-", 1)[0].lower()
    any_capital = base != "en"
    kept = _KEPT_DE if base == "de" else None
    removals = (
        _Removals(text, kind, label, language, past_citations, editions) if past_links else None
    )
    step = AbbreviationStep()
    certain = [
        *_short_forms(index, text, boxes(text, base, in_a_task_list=tasks), any_capital),
        *_short_forms(index, text, certain_forms(text, base), any_capital),
    ]
    for forms in (plain_maths(text, base), inline_maths(text, base)):
        certain += [
            edit
            for edit in _short_forms(index, text, forms, any_capital)
            if not any(
                sure.span.start < edit.span.end and edit.span.start < sure.span.end
                for sure in certain
            )
        ]
    # the "Lt." inside "Gen.-Lt." too: edits of one step that overlap make the step fail (#2937)
    sure = [(edit.span.start, edit.span.end) for edit in certain]
    listed = [
        *certain,
        *(
            edit
            for edit in step._edits(
                index, text, pattern, by_form, any_capital, removals, kept, language
            )
            if not any(start < edit.span.end and edit.span.start < end for start, end in sure)
        ),
    ]
    months = list(_months(index, text, base, any_capital))
    books = list(_books(index, text, base))
    named = {edit.span.start for edit in books}  # "1 Cor. 13:4" is no "Corollary"
    # the table's own reading comes first: "3 Abb. A" is a label
    taken = [(edit.span.start, edit.span.end) for edit in (*listed, *months)]
    shorts = [
        edit
        for edit in _short_forms(index, text, short_forms(text, base), any_capital)
        if not any(start < edit.span.end and edit.span.start < end for start, end in taken)
    ]
    others = [edit for edit in (*listed, *months, *shorts) if edit.span.start not in named]
    found = [*others, *books]
    if removals is not None and past_citations:
        # what only a second run would find, once citations and links are gone (#2860)
        found += _beside_removals(
            index, text, removals, found, (pattern, by_form), any_capital, kept, language
        )
    return sorted(found, key=lambda edit: edit.span.start)


# a removal with a short form's full stop before it, or a short form after it
_FORM_BEFORE = re.compile(r"[^\W\d_]\.[)\]]?\s?\Z")
_FORM_AFTER = re.compile(r"\s*[^\W\d_]{1,10}\.")


def _beside_removals(
    index: int,
    text: str,
    removals: _Removals,
    found: Sequence[Edit],
    entries: tuple[re.Pattern[str], dict[str, tuple[Abbreviation, ...]]],
    any_capital: bool,
    kept: re.Pattern[str] | None,
    language: str,
) -> Iterator[Edit]:
    """The short forms that read in full once the citations and links beside them are gone:
    "das 2. Btl. [12] kam" is "das 2. Btl. kam" to a second run. Those the printed text gives
    (`found`) stand; a form that a removal cuts in two is left to them."""
    gone = removals.everywhere()
    if not any(
        _FORM_BEFORE.search(text, max(0, start - 4), start) or _FORM_AFTER.match(text, end)
        for start, end in gone
    ):
        return
    places = []
    at = 0
    for start, end in gone:
        places += range(at, start)
        at = max(at, end)
    places += range(at, len(text))
    seen = "".join(text[place] for place in places)
    base = language.split("-", 1)[0].lower()
    taken = [(edit.span.start, edit.span.end) for edit in found]
    pattern, by_form = entries
    for edits in (
        _short_forms(index, seen, certain_forms(seen, base), any_capital),
        AbbreviationStep()._edits(index, seen, pattern, by_form, any_capital, None, kept, language),
        _short_forms(index, seen, short_forms(seen, base), any_capital),
    ):
        added = []
        for edit in edits:
            if edit.span.end == edit.span.start:
                continue
            start, end = places[edit.span.start], places[edit.span.end - 1] + 1
            if end - start != edit.span.end - edit.span.start:
                continue
            if any(first < end and start < last for first, last in taken):
                continue
            added.append((start, end))
            yield replace(edit, span=Span(index, start, end))
        taken += added


def _books(index: int, text: str, language: str) -> Iterator[Edit]:
    """The short names of biblical books before a verse, in full (`verses`)."""
    for (start, end), name, _ in verses(text, language):
        if name:
            yield Edit(
                Span(index, start, end),
                EditKind.REPLACE,
                reason=f'book "{text[start:end]}" read as "{name}"',
                step=AbbreviationStep.id,
                replacement=name,
            )


def _months(index: int, text: str, language: str, any_capital: bool) -> Iterator[Edit]:
    """The shortened months beside a day or a year, in full (`month_readings`)."""
    for start, end, words in month_readings(text, language):
        printed = text[start:end]
        if printed.endswith(".") and _ends_sentence(text, end, any_capital):
            end -= 1  # the full stop stays and still ends the sentence
        yield Edit(
            Span(index, start, end),
            EditKind.REPLACE,
            reason=f'month "{printed.strip()}" read as "{words.strip()}"',
            step=AbbreviationStep.id,
            replacement=words,
        )


_RATE_BEFORE = re.compile(r"\d[ \u00a0][^\W\d_]{1,6}/\Z")
_ERA = re.compile(r"\s(?:BCE?|CE|AD)\b")  # "the 12th c. BC" goes on


# prepositions, which end no sentence: "Zit. n. Meier", "Institut f. Physik" (#2876)
_GOES_ON = frozenset(
    {
        "also known as",
        "f\u00fcr",
        "zitiert nach",
        "Zitiert nach",
        "wegen",
        "K\u00f6nig von",
        "Herzog von",
        "in der",
        "siehe oben",
        "siehe unten",
        "siehe auch oben",
        "siehe auch unten",
    }
)


# a noun follows, which only a word that opens sentences does not: "1 Pck. Hefe" (#2882)
_BEFORE_A_NOUN = frozenset({"P\u00e4ckchen", "\u00c4quivalente", "\u00c4quivalent"})


def _short_forms(
    index: int, text: str, forms: Iterable[tuple[int, int, str]], any_capital: bool
) -> Iterator[Edit]:
    """The short forms only their surroundings make certain, in full (`short_forms`)."""
    for start, end, words in forms:
        printed = text[start:end]
        ends = _ends_sentence(text, end, any_capital) and not _ERA.match(text, end)
        if ends and _BRACKET_INSIDE.match(text, end):
            ends = False
        if words in _BEFORE_A_NOUN:
            ends = not text[end:].strip() or opens_sentence(text, end, "de")
        if words and printed.endswith(".") and ends and words not in _GOES_ON:
            end -= 1  # the full stop stays and still ends the sentence
        yield Edit(
            Span(index, start, end),
            EditKind.REPLACE if words else EditKind.REMOVE,
            reason=f'short form "{printed.strip()}" read as "{words.strip()}"'
            if words
            else "the full stop of a unit inside a sentence"
            if printed.strip() == "."
            else f'"{printed.strip()}" belongs to the words read beside it',
            step=AbbreviationStep.id,
            replacement=words,
        )


# "der Verl. (K\u00f6ln) druckte", "12 mo. (IQR 6\u201318).": the sentence goes on past the bracket,
# or ends after it. A bracket with a source may be removed: its number, year or link (#3027)
_BRACKET_INSIDE = re.compile(
    r"\s\((?!\s?[\d,;\s\u2013-]+\)|[^()]*(?:\d{4}|https?:|www\.|\bdoi))"
    r"[^()]{1,80}\)(?:[.,;:]|\s[a-z\u00e4\u00f6\u00fc\u00df])"
)
_AROUND = 96  # how far a rule reads on past a citation: more than any form and what follows


class _Removals:
    """Where the links step and the citations step remove text in a block, found once and
    only when asked: an abbreviation before a removed link reads as it does before what
    follows the link ("Kap. https://x.org/a (ebd.)" is "Kapitel (ebenda)", as a second run,
    without the link, reads it; #253), and so does one before a removed citation ("S. [12]
    2021" is "Seite 2021", #405). With `citations` False only the links are looked at;
    `editions` is the document's edition signal (D-812, #2094)."""

    def __init__(
        self,
        text: str,
        kind: BlockKind,
        label: str,
        language: str,
        citations: bool = True,
        editions: bool = False,
    ) -> None:
        self._text = text
        self._editions = editions
        self._kind = kind
        self._label = label
        self._language = language
        self._spans: tuple[tuple[int, int], ...] | None = None
        self._starts: list[int] = []
        self._citations: tuple[tuple[int, int], ...] | None = None if citations else ()

    def past(self, end: int) -> int | None:
        """The end of the removal that starts right after `end`, white space between. The
        removals are in order and never overlap: the first that starts at or after `end` is
        the only one to look at, found by bisection (linear on link-dense blocks)."""
        position = end
        while position < len(self._text) and self._text[position] in " \t\u00a0":
            position += 1  # linear: the matches are apart, so no white space is walked twice
        if self._spans is None:
            # the links step's pass over the block runs only once a link starts close by,
            # maybe after an opener it removes with the link ("<https://…>", "(see https://…)")
            near = position + _LEAD
            if not _LINK_START.search(self._text, position, near):
                return None  # cheap: no scheme, "www." or dotted host here
            window = self._text[position : position + _LINK_WINDOW]
            if not any(link.start < _LEAD for link in find_links(window)[:1]):
                return None
            language = self._language.split("-", 1)[0].lower()
            self._spans = unread_in(Unread.LINKS, self._text, language, self._kind, self._label)
            self._starts = [start for start, _ in self._spans]
        at = bisect_left(self._starts, end)
        if at < len(self._spans):
            start, stop = self._spans[at]
            if start <= position < stop:
                return stop
        return None

    def everywhere(self) -> list[tuple[int, int]]:
        """Every citation and link removed in the block, in text order, apart."""
        text = self._text
        language = self._language.split("-", 1)[0].lower()
        if self._citations is None:
            self._citations = (
                unread_in(Unread.CITATION_GUESS, text, language, editions=self._editions)
                if "(" in text or "[" in text
                else ()
            )
        if self._spans is None:
            self._spans = (
                unread_in(Unread.LINKS, text, language, self._kind, self._label)
                if _LINK_START.search(text)
                else ()
            )
            self._starts = [start for start, _ in self._spans]
        gone: list[tuple[int, int]] = []
        for start, end in sorted((*self._citations, *self._spans)):
            if gone and start < gone[-1][1]:
                gone[-1] = gone[-1][0], max(end, gone[-1][1])
            else:
                gone.append((start, end))
        return gone

    def without_citation(self, end: int) -> str | None:
        """What follows `end` once the citation that starts right after it is gone, white
        space between, and the citations after that one: the text a second run judges the
        abbreviation before, as far as any rule reads on. A removal may take the space
        before the bracket or the one after it, so the place is judged on what is left of
        both."""
        text = self._text
        position = end
        while position < len(text) and text[position] in " \t\u00a0":
            position += 1
        if text[position : position + 1] not in ("(", "[") or self._citations == ():
            return None
        if self._citations is None:
            # the citations step's rules run only once a bracket stands here
            language = self._language.split("-", 1)[0].lower()
            self._citations = unread_in(
                Unread.CITATION_GUESS, text, language, editions=self._editions
            )
        at = bisect_left(self._citations, (end, end))
        if at == len(self._citations) or not self._citations[at][0] <= position:
            return None
        rest, read_to = "", end
        for start, stop in self._citations[at:]:
            if start - read_to + len(rest) > _AROUND:
                break
            rest += text[read_to:start]
            read_to = stop
        return rest + text[read_to : read_to + _AROUND]

    def before_without_citations(self, start: int) -> str | None:
        """What stands right before `start` once the citations that end close before it are
        gone, as far back as any rule looks (`_BACK`), or None if no citation ends there:
        the text a second run judges an abbreviation after ("S. (Müller, 2019) 12 f." is "S.
        12 f." then, #1710)."""
        text = self._text
        low = max(0, start - _BACK)
        if self._citations == () or not any(text.find(c, low, start) >= 0 for c in ")]"):
            return None
        if self._citations is None:
            language = self._language.split("-", 1)[0].lower()
            self._citations = unread_in(
                Unread.CITATION_GUESS, text, language, editions=self._editions
            )
        at = bisect_left(self._citations, (start, start))
        if at == 0 or self._citations[at - 1][1] <= low:
            return None
        pieces: list[str] = []
        left, read_from = _BACK, start
        while at > 0 and left > 0:
            at -= 1
            begin, stop = self._citations[at]
            stop = min(stop, read_from)  # a citation never holds the abbreviation
            pieces.append(text[max(stop, read_from - left) : read_from])
            left -= read_from - stop
            read_from = begin
        if left > 0:
            pieces.append(text[max(0, read_from - left) : read_from])
        return "".join(reversed(pieces))


_LEAD = 48  # an opener and lead words the links step removes before a link, at most
_LINK_WINDOW = 512  # enough to see that a link starts
# what a link may start with: a scheme, "www." or a host with a dot ("x.org/a")
_LINK_START = re.compile(r"(?:https?:|ftp:|mailto:|www\.|doi|[\w-]+(?:\.[\w-]+)+[/:])", re.I)


def _key(printed: str) -> str:
    """The form as `_compiled` lists it. Its pattern ignores case, for which Python also takes
    a dotless and a dotted capital i for an "i", and `casefold` does not (#2932)."""
    plain = printed.replace("\u0131", "i").replace("\u0130", "i")
    return " ".join(plain.split()).casefold()


@cache
def _compiled(
    entries: tuple[Abbreviation, ...],
) -> tuple[re.Pattern[str], dict[str, tuple[Abbreviation, ...]]]:
    """One pattern for every printed form, longest first, and the entries of each form
    without case (two only for forms told apart by case, such as "S." and "s.")."""
    by_form: dict[str, tuple[Abbreviation, ...]] = {}
    for entry in entries:
        for form in entry.printed:
            by_form[_key(form)] = (*by_form.get(_key(form), ()), entry)
    forms = sorted(by_form, key=len, reverse=True)
    alternatives = "|".join(r"\s".join(map(re.escape, form.split(" "))) for form in forms)
    # no letter or digit before it (a full stop may be: "Fig.FIG. 3" is two, each read);
    # what may follow is the entry's `before`
    pattern = re.compile(rf"(?<!\w)(?:{alternatives})", re.IGNORECASE)
    return pattern, by_form


def _case_fits(printed: str, entry: Abbreviation) -> bool:
    """True for a form as listed, with its first letter in the other case, or in capitals.

    Capitals count only for a one-word form ("FIG."): "S.T." and "I.E." are initials. An
    `exact_case` entry fits only as printed.
    """
    flat = " ".join(printed.split())
    if entry.exact_case:
        return any(flat == " ".join(form.split()) for form in entry.printed)
    return any(
        flat == form or flat[1:] == form[1:] or (flat == form.upper() and form.count(".") == 1)
        for form in entry.printed
    )


def _in_dotted_chain(text: str, start: int, printed: str) -> bool:
    """True for a form that starts with a lone letter and its full stop, glued after another
    lone letter and full stop: "s." in "a.s." or "u." in "a.u." belongs to a chain of
    initials, which says nothing of "siehe" or "und", so it stays as printed (#1343). A longer
    word before keeps its form apart ("Fig.FIG. 3" is two, each read)."""
    if len(printed) < 2 or not printed[0].isalpha() or printed[1] != ".":
        return False
    return (
        start >= 2
        and text[start - 1] == "."
        and text[start - 2].isalpha()
        and (start == 2 or not text[start - 3].isalnum())
    )


def _fits_where_read(
    text: str, end: int, entry: Abbreviation, any_capital: bool, removals: _Removals | None
) -> bool:
    """True if what follows the abbreviation at `end` is what its entry is read before, as a
    second run sees it. A label abbreviation before a citation the citations step removes
    right after it is judged by what follows the removal only: the citation's bracket is no
    label, and "Eq. (Smith, 2019) / Table" is "Eq. / Table" then, as a second run reads it
    (#2000). Before the sentence's full stop the printed text decides: the citations step
    keeps that full stop because the abbreviation is read with its own, judged with the
    citation still there ("Siehe Kap. (Müller, 2019). Dann" is "Siehe Kapitel. Dann", #227),
    and judged past the citation the abbreviation would keep its full stop beside the
    sentence's."""
    if removals is None:
        return _place_fits(text, end, entry, any_capital)
    if entry.before == "label":
        rest = removals.without_citation(end)
        if rest is not None and not rest.lstrip(" \t\u00a0").startswith("."):
            return _place_fits(rest, 0, entry, any_capital)
    return (
        _place_fits(text, end, entry, any_capital)
        or (
            (after := removals.past(end)) is not None
            and _place_fits(text, after, entry, any_capital)
        )
        or (
            (rest := removals.without_citation(end)) is not None
            and _place_fits(rest, 0, entry, any_capital)
        )
    )


def _place_fits(text: str, end: int, entry: Abbreviation, any_capital: bool = False) -> bool:
    follows = (_FOLLOWS_ANY_CAPITAL if any_capital else _FOLLOWS).get(entry.before)
    if follows is None:  # "anything": a word of its own, no letter or digit glued after it
        return end == len(text) or not text[end].isalnum()
    return follows.match(text, end) is not None


def _ends_sentence(text: str, end: int, any_capital: bool = False) -> bool:
    following = _NEXT_SENTENCE_ANY_CAPITAL if any_capital else _NEXT_SENTENCE
    rest = text[end:].strip()
    if any_capital and rest in _CLOSING_QUOTES:
        return bool(rest)  # "Er schrieb „usw.“" at the block's end (#342)
    return not rest or following.match(text, end) is not None


# a page number, maybe a range, after "S." or "Seite(n)", right before "f." (#231, D-646)
_NUMBER_BEFORE = re.compile(r"\d\s?\Z")
_PAGE_BEFORE = re.compile(r"(?:(?<![^\W\d_])S\.|\bSeiten?)\s*\d+(?:\s*[-\u2013\u2014]\s*\d+)?\s+\Z")


def _stands_after(
    before: re.Pattern[str], text: str, start: int, removals: _Removals | None
) -> bool:
    """True if what `before` finds stands right before `start`, as printed or once the
    citations the citations step removes there are gone, between "S." and the page number
    or between the number and the abbreviation: a second run judges that text (#1710)."""
    if before.search(text, max(0, start - _BACK), start) is not None:
        return True
    if removals is None:
        return False
    rest = removals.before_without_citations(start)
    return rest is not None and before.search(rest) is not None


_BACK = 32  # how far back a number's label and the number stand: "Seiten 123 bis 125 "


# a paragraph's number after "Abs." or "Absatz", right before "S." (#264), or a law's section
# with no paragraph: "§ 6 S. 2 BGB" (#2729), or one in the short form: "§ 280 I S. 1" (#3088)
_PARAGRAPH_BEFORE = re.compile(
    r"(?:(?<![^\W\d_])Abs\.|\bAbsatz)\s*\d+[a-z]?\s+\Z"
    r"|(?:§|\bParagrafen)\s*(?:\d+[a-z]?(?:,|\sund)\s+)*\d+[a-z]?(?:\s[IVX]{1,5})?\s+\Z"
)


# ... or before a half sentence: "S. 1 Hs. 2" is "Satz 1 Halbsatz 2"
_HALF_SENTENCE_AFTER = re.compile(r"\s*\d+\s+Hs\.")


# a sentence's number after "S." or "Satz", right before "Hs." (#264)
_SENTENCE_BEFORE = re.compile(r"(?:(?<![^\W\d_])S\.|\bSatz)\s*\d+\s+\Z")


# what goes on with a law citation after "a. F." (#264): a word in capitals
# ("BDSG", "GG"), "§", or a label word and its number ("Satz 2"); a listed label
# abbreviation ("Abs.", "Nr.", "S.") is checked against the list
# a law's name goes on with the citation: capitals ("BDSG"), or capitals and lower case ending
# in a capital ("StGB", "UrhG", "BVerfG"), "§", or a part of a law and its number
_CITATION_GOES_ON = re.compile(
    rf"\s+(?:[{_UPPER}]{{2,}}(?![{_LOWER}])|[{_UPPER}](?:[{_LOWER}]*[{_UPPER}])+"
    rf"(?![{_LOWER}{_UPPER}])|§|(?:Satz|Absatz|Artikel|Nummer|Paragraph|Paragrafen)\s+\d)"
)
_NEXT_FORM = re.compile(r"\s+(\S+?\.)")


def _citation_goes_on(text: str, end: int, by_form: dict[str, tuple[Abbreviation, ...]]) -> bool:
    if _CITATION_GOES_ON.match(text, end):
        return True
    form = _NEXT_FORM.match(text, end)
    return form is not None and any(
        entry.before in ("label", "number") and form.group(1) in entry.printed
        for entry in by_form.get(_key(form.group(1)), ())
    )


def _after_name(text: str, start: int) -> bool:
    """True if the word right before starts with a capital: "Müller u. a. (2019)" names
    authors, "gilt u. a. 2019" does not (#228)."""
    word = _NAME_BEFORE.search(text, max(0, start - 64), start)
    return word is not None and word.group(1).isupper()


def _cased(reads: str, printed: str) -> str:
    first = reads[0].upper() if printed[0].isupper() else reads[0].lower()
    return first + reads[1:]
