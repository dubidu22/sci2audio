"""Words hyphenated at a line end, read as one word (TP-02).

Layout keeps the printed lines, so "develop-" / "ment" arrives as "develop-\\nment". A plain
line break is read as a space by the utterance cutter (D-98); a hyphen at a line end is this
step's decision. One written rule, tested on every line-end hyphen of the corpus papers
(`tests/regression/line-end-hyphens-en.toml`). For a hyphen (- or U+2010) followed by a
line break, maybe past lone accents and clean-up characters the Unicode step removes (#1948,
#2128), with *before* the word ending in the hyphen and *after* the word starting the next
line, the first rule that applies decides:

1. Not letters on both sides ("2019-/2020", "COVID-/19", "J.-/P."): keep the hyphen; if no
   letter or digit follows, or white space comes before, no edit. In German a sign the
   statistics step reads as words counts as a digit ("Abb.-/≠" is "Abb.-ungleich", #970).
2. Suspended hyphen: *after* is a conjunction of the language ("and", "or", "nor"; German
   "und", "oder", "bis", "sowie", ...: "pre-/and post-test", "Wohnungs-/und Sozialarbeit"): no
   edit, the line break is read as a space, as printed.
3. The document's own spelling: the form it prints more often outside line ends, joined
   ("development") or hyphenated ("pre-training"), wins; a tie keeps the hyphen.
4. A compound by its look: *before* is one letter ("x-/axis"), ends in a capital ("PP-"),
   already holds a hyphen ("state-of-the-/art"), or *after* starts with a capital
   ("non-/English"): keep the hyphen. Also keep it when the last part of *before* is
   lower case without a vowel ("km-/long"), or in English when a number precedes *before*
   with at most a space and *after* is a measure word ("10 min-/long", #2164).
   German (#240): a hyphen already in *before* counts
   before a lower-case *after* only when *before*'s last part is a chain word ("Ende-zu-",
   "Peer-to-"); otherwise the word was split again ("Datenschutz-Grundverord-/nung") and the
   rule goes on with that last part. English (#423): the document's own spelling decides
   instead; *before*'s last part, if no chain word, and a lower-case *after* are joined
   only when the document prints them joined elsewhere, alone or inside a hyphenated word
   ("non-differen-/tiable" when it prints "differentiable"), and not both as words of their
   own; without that evidence the hyphen is kept ("root-mean-/square", "burn-in-/period").
5. *before* is "self", or *after* is a word that mostly ends a compound (`SECOND_WORDS`):
   keep the hyphen. English only: German writes such compounds closed ("kontextabhängig").
   German only (#223): an adjective pair keeps the hyphen ("deutsch-/französischen"):
   *before*'s last part is lower case and ends in an adjective ending (`ADJECTIVE_ENDINGS`)
   after at least 3 letters, and *after* ends in one with an inflection (`INFLECTIONS`) after
   at least 4 letters. A capital *after* was kept by rule 4 already.
6. Otherwise join. English, in a document set with TeX's American hyphenation patterns
   (ADR 0003, #1870): keep the hyphen where the patterns allow no break in the joined word
   ("burn-/in" is "burn-in": "burnin" has no break after "burn", #1336). A document was set
   with them when its file names a TeX program as its Creator or Producer (#2097: InDesign
   breaks often enough where the patterns do to pass the share), at least `VETO_MIN_JOINS`
   of the words its own spelling joins (rule 3) are words the patterns know, and
   `VETO_SHARE` percent of those were split at a break the patterns allow; otherwise rule 6
   joins as before. The patterns only ever keep a hyphen rule 6 would join (`hyphenation`).

Joining removes the hyphen and the line break; keeping removes only the line break, so
"state-of-the-art" is read as one word. English (D-152) and German (#96, D-475): the words
of rules 2 and 5 come from the language's row of `WORDS`; the rest is the same rule. Rule 4's
capital test holds for German too: a line-end split never capitalises the rest of a word, so
"Corona-/Pandemie" is a hyphen the author wrote and "Sozial-/arbeit" a split word. No word
list of the language's vocabulary (D-149, amended by ADR 0003: the patterns say where a
typesetter may break a word, not which words there are). Runs last among the inline steps
(D-150).
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from sci2audio.core import BlockKind, Document, Edit, EditKind, Metadata, Span
from sci2audio.textprep.characters import ACCENTS, INVISIBLE
from sci2audio.textprep.hyphenation import american
from sci2audio.textprep.readings import BlockView, Unread, readings_of, second_run, unread_in
from sci2audio.textprep.steps import Category, Stage, StepContext, TextStep

HYPHENS = "-\u2010"  # hyphen-minus and HYPHEN
SUSPENDED = frozenset({"and", "or", "nor"})  # "pre- and post-test"
SELF = "self"
# rule 4: the last part before the hyphen in "state-of-the-art", "end-to-end",
# "man-in-the-middle"; never joined by the document's spelling ("semi-in-/finite" stays
# hyphenated though the document prints "infinite", #423)
CHAIN_WORDS_EN = frozenset({"to", "of", "the", "and", "on", "at", "by", "for", "or", "it", "in"})
_VOWELS = frozenset("aeiouy")  # _plain folds ä, ö and ü to a, o and u
_NUMBER_BEFORE = re.compile(r"\d ?\Z")
SECOND_WORDS = frozenset(
    {
        "based", "related", "specific", "dependent", "independent", "driven", "oriented",
        "aware", "grained", "level", "free", "scale", "wide", "sized", "term", "order",
    }
)  # fmt: skip


@dataclass(frozen=True)
class HyphenWords:
    """The words of one language that rules 2 and 5 look for, lower case."""

    suspended: frozenset[str]  # rule 2: conjunctions after a suspended hyphen
    self_words: frozenset[str] = frozenset()  # rule 5: a first part that keeps its hyphen
    second_words: frozenset[str] = frozenset()  # rule 5: words that mostly end a compound
    # rule 2: conjunctions printed short, which count only with their full stop ("u.")
    abbreviated: frozenset[str] = frozenset()
    # rule 2: conjunctions that count only before a second word ("als" before "auch"; a bare
    # "als" is often the rest of a split word: "Materi-/als")
    paired: tuple[tuple[str, str], ...] = ()
    # rule 4 (#240, #423): a hyphenated *before* counts before a lower-case *after* only when
    # its last part is one of these, as printed; with `split_again` off it always counts
    split_again: bool = False
    chain_words: frozenset[str] = frozenset()
    # Rule 4 needs a number here or "be-/long" would keep its hyphen.
    measure_words: frozenset[str] = frozenset()
    # rule 4 (#423): a hyphenated *before* is joined only on the document's spelling
    split_by_spelling: bool = False
    adjective_pairs: bool = False  # rule 5 (#223)
    tex_patterns: bool = False  # rule 6: TeX's American patterns may veto a join (#1870)


WORDS: dict[str, HyphenWords] = {
    "en": HyphenWords(
        SUSPENDED,
        frozenset({SELF}),
        SECOND_WORDS,
        chain_words=CHAIN_WORDS_EN,
        measure_words=frozenset({"long", "thick", "wide", "high", "deep", "tall", "old", "thin"}),
        split_by_spelling=True,
        tex_patterns=True,
    ),
    # "Kinder-/und Jugendhilfe", "Ein-/oder Ausgang", "Haus-/noch Gartenarbeit" (#96);
    # "Kinder-/u. Jugendhilfe", "Lehr-/vs. Lernprozesse", "sowohl Lehr-/als auch Lernprozesse"
    "de": HyphenWords(
        frozenset(
            {"und", "oder", "bis", "sowie", "bzw", "beziehungsweise", "noch", "respektive"}
            | {"versus"}
        ),
        abbreviated=frozenset({"u", "o", "vs", "resp"}),
        paired=(("als", "auch"),),
        split_again=True,
        # "Ende-zu-/ende", "Schritt-für-/schritt"; English words in German compounds:
        # "Peer-to-/peer", "State-of-the-/art", "Do-it-/yourself"
        chain_words=frozenset(
            {"zu", "an", "in", "um", "auf", "bei", "für", "vor", "von", "aus", "mit", "nach"}
            | {"über", "und", "oder", "bis", "im", "am", "zum", "zur"}
            | CHAIN_WORDS_EN
        ),
        adjective_pairs=True,
    ),
}
# rule 5, German (#223): the endings of an adjective and the inflections after them. "ell"
# only after i, u, r, n or m ("materiell", "aktuell", "kulturell", "traditionell", "formell"),
# so "fertig-/stellen" and "gesell-/schaftlichen" stay joined (measured, plan PR 4)
ADJECTIVE_ENDINGS = ("sch", "lich", "ig", "al", "iv", "iell", "uell", "rell", "nell", "mell", "är")
INFLECTIONS = ("e", "en", "er", "es", "em")
_STEM_BEFORE = 3  # letters before the ending: not "al-/ternative"
_STEM_AFTER = 4  # letters before ending and inflection: not "mittelal-/terlichen"
# a "-" at a line end in a formula is a minus, in a table often an empty cell, in code part
# of the code (D-545)
SKIPPED_KINDS = frozenset({BlockKind.FORMULA, BlockKind.TABLE, BlockKind.CODE})

# a TeX accent set apart ("Kl\u00a8aui") is part of its word (#98)
_ACCENT_CLASS = re.escape("".join(ACCENTS))
_LETTERS = rf"(?:[^\W\d_]|[{_ACCENT_CLASS}])+"
_CHAIN = rf"{_LETTERS}(?:[{HYPHENS}]{_LETTERS})*"  # letters, maybe joined by hyphens
# what stands between a hyphen and its line break hides neither when the Unicode step removes
# it, a lone accent (#1948) or an invisible character (#2128): a second run finds the hyphen
# right before the line break. That step's own result judges it (`_removed`); a letter, a
# digit, white space or a hyphen it never removes
_LINE_END = re.compile(rf"[{HYPHENS}](?:[{_ACCENT_CLASS}]|[^\w\s{re.escape(HYPHENS)}])*\n")
# where a word split at a line end is no evidence, the same characters as they stand in
# printed text; the soft hyphen before a line break goes with it, which no second run sees
_BETWEEN = _ACCENT_CLASS + re.escape("".join(sorted(INVISIBLE)))
_BEFORE = re.compile(rf"{_CHAIN}\Z")
_AFTER = re.compile(_CHAIN)
_WORD = re.compile(rf"(?<![^\W\d_])(?<![{_ACCENT_CLASS}]){_CHAIN}")
_MASKED_LINE_END = re.compile(rf"[{HYPHENS}\u00ad][{_BETWEEN}]*\n")
# a word split at a line end with what is glued to it ("non-differen-\ntiable"): none of its
# parts is evidence ("differen" would be a part of its own, #423)
_SPLIT_TOKEN = re.compile(rf"\S*[{HYPHENS}\u00ad][{_BETWEEN}]*\n\S*")
_TOKEN_BEFORE = re.compile(r"\S+\Z")
_TOKEN_AFTER = re.compile(r"\S+")
_LOOK_BACK = 200  # longest word looked at before a hyphen
# rule 6's veto is on when at least this many of the document's spelling-settled joins are
# judged by the patterns, and this share of them in percent fall on their breaks. Measured
# on the corpus (docs/decisions/2026-12-05-1870.md): the TeX-set papers put 97.5 to 100
# percent of them on the patterns' breaks, the German paper 53. Not 5, which would fix the
# short seaborn paper's one miss (#1888, docs/decisions/2026-12-05-1888.md): a short document
# hyphenated by other software with 3 in 4 of its breaks on pattern points would switch the
# veto on by chance about 1 time in 4 (0.75 to the 5th), and 20 brings that to about 2.4 in
# 100 (19 or 20 of 20)
VETO_MIN_JOINS = 20
VETO_SHARE = 95
# the switch's other condition (#2097, docs/decisions/2026-12-08-2097.md): a file a TeX
# program made names it as its Creator or Producer ("pdfTeX-1.40.25", "LaTeX with hyperref",
# "LuaHBTeX", "arXiv GenPDF (tex2pdf:...)", "xdvipdfmx"), measured on every corpus PDF. The
# share alone cannot tell: InDesign put 33 of the eLife paper's 34 joins on a pattern break
TEX_PROGRAM = re.compile(r"tex\b|tectonic|tex2pdf|dvipdfm|dvips", re.IGNORECASE)


@dataclass(frozen=True)
class _Decision:
    """What the rules decided for one line-end hyphen, and what the patterns say of it."""

    edits: tuple[Edit, ...]
    by_spelling: bool = False  # rule 3 joined it
    # for a join by rule 3 or 6: True if the patterns allow the break, None if not theirs to
    # judge (German, or a letter other than a to z)
    on_a_break: bool | None = None
    veto: tuple[Edit, ...] = ()  # the keep that replaces rule 6's join when the veto is on


class LineEndHyphenStep(TextStep):
    """Join a word split by a hyphen at a line end, or keep a real hyphen (TP-02)."""

    id = "line-end-hyphens"
    languages = ("en", "de")
    category = Category.CHARACTERS
    stage = Stage.INLINE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        language = context.language.split("-", 1)[0].lower()
        words = WORDS[language]
        spelling: Counter[str] | None = None
        parts: Counter[str] | None = None
        run = second_run(self.id, document, context)
        decisions: list[_Decision] = []
        for index, block in enumerate(document.blocks):
            if block.kind in SKIPPED_KINDS or not _LINE_END.search(block.text):
                continue
            if spelling is None:
                spelling = printed_words(document)
                parts = printed_parts(document) if words.split_by_spelling else None
            signs: frozenset[int] | None = None
            removed: frozenset[int] | None = None
            for match in _LINE_END.finditer(block.text):
                hyphen, line_break = match.start(), match.end() - 1
                if line_break > hyphen + 1:
                    if removed is None:
                        removed = _removed(block.text, context.language)
                    # a character a second run still finds there, or a line break that goes
                    # with a soft hyphen before it, so a second run finds no line end
                    if line_break in removed or not removed.issuperset(
                        range(hyphen + 1, line_break)
                    ):
                        continue
                text, starts = block.text, match.end()
                if text[starts : starts + 1] and not (
                    text[starts].isalnum() or text[starts].isspace()
                ):
                    # what the Unicode step takes from the next line's start hides no word
                    # there: "develop-", a soft hyphen, "ment" (#3034)
                    if removed is None:
                        removed = _removed(block.text, context.language)
                    while starts in removed:
                        starts += 1
                    text = text[: match.end()] + text[starts:]
                sign_after = False
                if language == "de" and _SIGN_AFTER.match(block.text, match.end()):
                    if signs is None:
                        signs = _signs_read(run.block(index))
                    sign_after = match.end() in signs
                decisions.append(
                    self._decide(
                        text,
                        hyphen,
                        line_break,
                        index,
                        spelling,
                        words,
                        sign_after,
                        parts,
                    )
                )
        # the switch needs every spelling-settled join of the document, so it comes last
        veto = _made_by_tex(document.content.metadata) and _set_with_the_patterns(decisions)
        return [
            edit
            for decision in decisions
            for edit in (decision.veto if veto and decision.veto else decision.edits)
        ]

    def joined(self, document: Document, context: StepContext) -> dict[int, frozenset[int]]:
        """Where this step joins a word split at a line end, per block: the positions of the
        hyphens it takes away. A step that reads the first part of such a word on its own
        asks here, as the decision is the document's (rule 3, the patterns' switch), which no
        reading of one block's text knows (#1287)."""
        found: dict[int, set[int]] = {}
        for edit in self.find(document, context):
            if document.blocks[edit.span.block].text[edit.span.start] in HYPHENS:
                found.setdefault(edit.span.block, set()).add(edit.span.start)
        return {block: frozenset(hyphens) for block, hyphens in found.items()}

    def _decide(
        self,
        text: str,
        hyphen: int,
        line_break: int,
        block: int,
        spelling: Counter[str],
        words: HyphenWords,
        sign_after: bool = False,
        parts: Counter[str] | None = None,
    ) -> _Decision:
        """The edit for the hyphen at `hyphen` and the line break at `line_break` after it (only
        characters the Unicode step removes between them), if any, and what the patterns say of a
        join. With `sign_after` a sign the German statistics step reads as words starts the
        next line; `parts` counts the parts of the printed words where rule 4 asks them
        (English)."""
        previous = text[hyphen - 1 : hyphen]
        following = text[line_break + 1 : line_break + 2]
        if not (_is_letter(previous) and _is_letter(following)):
            if not kept_next_to_a_digit_or_mark(text, hyphen, line_break, sign_after):
                return _Decision(())  # a dash between words, or nothing to join to
            before = _TOKEN_BEFORE.search(text, max(0, hyphen - _LOOK_BACK), hyphen)
            after = _TOKEN_AFTER.match(text, line_break + 1)
            word = (
                f"{before.group() if before else ''}{text[hyphen]}{after.group() if after else ''}"
            )
            return _Decision(self._keep(block, line_break, word, "next to a digit or mark"))
        before_match = _BEFORE.search(text, max(0, hyphen - _LOOK_BACK), hyphen)
        after_match = _AFTER.match(text, line_break + 1)
        if before_match is None or after_match is None:  # unreachable: letters on both sides
            return _Decision(())
        before, after = before_match.group(), after_match.group()
        # the parts as they are read: accents left out, ligatures as their letters
        first_after = _plain(re.split(f"[{HYPHENS}]", after, maxsplit=1)[0])
        last_before = _plain(re.split(f"[{HYPHENS}]", before)[-1])
        hyphenated = f"{before}{text[hyphen]}{after}"
        # "and" itself split at the next line end ("and-\nab") is not a conjunction
        split_again = text[after_match.end() : after_match.end() + 1] in tuple(HYPHENS)
        one_word = not re.search(f"[{HYPHENS}]", after)
        if _suspended(first_after.lower(), text, after_match.end(), words) and (
            one_word and not split_again
        ):
            return _Decision(())
        joined_count = spelling[_key(before + after)]
        hyphenated_count = spelling[_key(hyphenated)]
        if joined_count or hyphenated_count:
            if hyphenated_count >= joined_count:
                keep = self._keep(block, line_break, hyphenated, "the document prints it so")
                return _Decision(keep)
            join = self._join(
                block, hyphen, line_break, before + after, "the document prints it so"
            )
            return _Decision(join, True, _on_a_break(before, after, words))
        last_part = re.split(f"[{HYPHENS}]", before)[-1]  # as printed
        chained = re.search(f"[{HYPHENS}]", before) is not None
        if chained and words.split_again:  # a capital after keeps it below anyway
            chained = last_part in words.chain_words  # else split again (#240)
        # any case: a title prints "Semi-In-finite" as it prints "semi-in-finite"
        elif chained and parts is not None and last_part.casefold() not in words.chain_words:
            joined = _split_again_printed(last_before, first_after, parts)
            if joined is not None:
                why = f'the document prints "{joined}"'
                return _Decision(self._join(block, hyphen, line_break, before + after, why))
        start = before_match.start()
        if (
            len(last_before) == 1
            or last_before[-1:].isupper()
            or chained
            or first_after[:1].isupper()
            or (last_before.islower() and _VOWELS.isdisjoint(last_before))
            or (
                first_after in words.measure_words
                and _NUMBER_BEFORE.search(text, max(0, start - 2), start)
            )
        ):
            return _Decision(self._keep(block, line_break, hyphenated, "a compound"))
        if last_before.lower() in words.self_words or first_after.lower() in words.second_words:
            return _Decision(self._keep(block, line_break, hyphenated, "a compound"))
        if words.adjective_pairs and _adjective_pair(last_part, after):
            return _Decision(self._keep(block, line_break, hyphenated, "an adjective pair"))
        join = self._join(block, hyphen, line_break, before + after, "")
        on_a_break = _on_a_break(before, after, words)
        if on_a_break is not False:
            return _Decision(join, on_a_break=on_a_break)
        why = "TeX's American hyphenation patterns allow no break there"
        keep = self._keep(block, line_break, hyphenated, why)
        return _Decision(join, on_a_break=False, veto=keep)

    def _keep(self, block: int, line_break: int, word: str, why: str) -> tuple[Edit, ...]:
        return (
            Edit(
                Span(block, line_break, line_break + 1),
                EditKind.REMOVE,
                reason=f'hyphen at a line end kept, read as one word: "{word}" ({why})',
                step=self.id,
            ),
        )

    def _join(
        self, block: int, hyphen: int, line_break: int, word: str, why: str
    ) -> tuple[Edit, ...]:
        reason = f'word split at a line end joined: "{word}"' + (f" ({why})" if why else "")
        # the characters between stay the Unicode step's, which runs first and would win an
        # edit over them: the hyphen and the line break go apart (#1948, #2128)
        spans = (
            [Span(block, hyphen, line_break + 1)]
            if line_break == hyphen + 1
            else [Span(block, hyphen, hyphen + 1), Span(block, line_break, line_break + 1)]
        )
        return tuple(Edit(span, EditKind.REMOVE, reason=reason, step=self.id) for span in spans)


def kept_next_to_a_digit_or_mark(
    text: str, hyphen: int, line_break: int, sign_after: bool = False
) -> bool:
    """Rule 1: True if the hyphen at `hyphen`, with its line break at `line_break` (only
    characters the Unicode step removes between them), is kept and read with what starts the next
    line because letters do not stand on both sides: something other than white space before
    it, and a letter or a digit after the line break, or with `sign_after` a sign the German
    statistics step reads as words. The statistics step asks it too, so a "-" after a sign is
    a minus glued to its number just where a second run finds it glued ("<-\n3" is "<-3",
    #2153)."""
    previous = text[hyphen - 1 : hyphen]
    following = text[line_break + 1 : line_break + 2]
    if _is_letter(previous) and _is_letter(following):
        return False
    # a sign read as words is kept to the hyphen as a digit is: left with its line break, its
    # words would be decided by the rules on a second run ("Abb.-\n≠" is "Abb.-\nungleich"
    # then, #970)
    return bool(previous) and not previous.isspace() and (following.isalnum() or sign_after)


def _removed(text: str, language: str) -> frozenset[int]:
    """Where the characters the Unicode step removes from `text` stand, judged as that step
    judges them: the lone accents it drops, in the job's whole language tag, and its
    clean-up characters (invisible characters, soft hyphens with the line break after them,
    stray accents)."""
    return frozenset(
        at
        for kind in (Unread.DROPPED_ACCENTS, Unread.CLEAN_UP)
        for start, end in unread_in(kind, text, language)
        for at in range(start, end)
    )


def _on_a_break(before: str, after: str, words: HyphenWords) -> bool | None:
    """For a join of *before*'s last part and *after*'s first part, as printed: True if TeX's
    American patterns allow a break between them, False if not; None where they are not
    asked: a language without them, or a letter other than a to z, which the patterns do not
    know ("naïve"). A ligature counts as its letters: TeX set them after it hyphenated."""
    if not words.tex_patterns:
        return None
    last = unicodedata.normalize("NFKC", re.split(f"[{HYPHENS}]", before)[-1])
    first = unicodedata.normalize("NFKC", re.split(f"[{HYPHENS}]", after, maxsplit=1)[0])
    word = last + first
    if not (word.isascii() and word.isalpha()):
        return None
    return len(last) in american().breaks(word)


def _made_by_tex(metadata: Metadata) -> bool:
    """True if the file names a TeX program as its Creator or Producer (`TEX_PROGRAM`)."""
    return any(TEX_PROGRAM.search(field) for field in (metadata.creator, metadata.producer))


def _set_with_the_patterns(decisions: list[_Decision]) -> bool:
    """True if the document's own spelling-settled joins show it was set with TeX's American
    patterns: at least `VETO_MIN_JOINS` of them the patterns judge, and `VETO_SHARE` percent
    of those on a break the patterns allow."""
    judged = [d.on_a_break for d in decisions if d.by_spelling and d.on_a_break is not None]
    on_breaks = sum(1 for on in judged if on)
    return len(judged) >= VETO_MIN_JOINS and 100 * on_breaks >= VETO_SHARE * len(judged)


# a character that may start a sign the German statistics step reads as words ("≠", "<", "⇒")
_SIGN_AFTER = re.compile(r"[^\w\s]")


def _signs_read(view: BlockView) -> frozenset[int]:
    """Where the signs start that the German statistics step reads as words in a block."""
    found = view.through("signs").edits(lambda read: _statistics_de(view.index, read))
    return frozenset(edit.span.start for edit in found)


def _statistics_de(index: int, read: str) -> list[Edit]:
    return [
        Edit(Span(index, r.start, r.end), EditKind.REPLACE, "statistics", "statistics", r.words)
        for r in readings_of("statistics", read, "de")
        if r.words.strip()
    ]


def _suspended(word: str, text: str, end: int, words: HyphenWords) -> bool:
    """True if `word`, which ends at `end`, is a conjunction after a suspended hyphen (rule 2):
    a listed word; a short form with its full stop ("u.", "vs."); or a paired word before its
    partner ("als auch")."""
    if word in words.suspended:
        return True
    if word in words.abbreviated:
        return text[end : end + 1] == "."
    return any(
        word == first and re.match(rf"\s+{second}\b", text[end:], re.IGNORECASE) is not None
        for first, second in words.paired
    )


def _adjective_pair(before: str, after: str) -> bool:
    """True if `before` (the last part before the hyphen) and `after` read as an adjective pair
    (rule 5, German, #223): `before` lower case and ending in an adjective ending, `after`
    ending in one with an inflection, each after enough letters of a stem."""
    if not before[:1].islower():
        return False
    return any(
        before.endswith(ending) and len(before) - len(ending) >= _STEM_BEFORE
        for ending in ADJECTIVE_ENDINGS
    ) and any(
        after.endswith(ending + inflection) and len(after) - len(ending + inflection) >= _STEM_AFTER
        for ending in ADJECTIVE_ENDINGS
        for inflection in INFLECTIONS
    )


def printed_words(document: Document) -> Counter[str]:
    """How often each word is printed in the document, outside line-end hyphens.

    Words are letters, maybe joined by hyphens ("pre-training"), compared without case and
    as they are read (`_plain`: a ligature counts as its letters, an accent is left out).
    """
    counts: Counter[str] = Counter()
    for block in document.blocks:
        text = _MASKED_LINE_END.sub("\x00", block.text)  # a split word is no evidence
        counts.update(_key(word) for word in _WORD.findall(text))
    return counts


def printed_parts(document: Document) -> Counter[str]:
    """How often each part of a printed word is printed, alone or inside a hyphenated word
    ("non-differentiable" counts "non" and "differentiable"), outside words split at a line
    end, keyed as `printed_words`."""
    counts: Counter[str] = Counter()
    for block in document.blocks:
        text = _SPLIT_TOKEN.sub(" ", block.text)
        for word in _WORD.findall(text):
            counts.update(_key(word).split("-"))
    return counts


def _split_again_printed(last: str, first: str, parts: Counter[str]) -> str | None:
    """The joined word if the document's spelling says `last` and `first` (around a line-end
    hyphen after a hyphenated word) are one word split again (rule 4, English, #423): it
    prints them joined and not both as words of their own."""
    if len(last) < 2 or last[-1:].isupper() or not first[:1].islower():
        return None
    joined = _key(last + first)
    if not parts[joined] or (parts[_key(last)] and parts[_key(first)]):
        return None
    return last + first


def _key(word: str) -> str:
    return _plain(word).replace("\u2010", "-").casefold()


def _plain(word: str) -> str:
    """The word as it is read: TeX accents and combining marks left out, ligatures and
    maths letters folded ("Kl\u00a8aui" and "Kl\u00e4ui" are both "Klaui", "\ufb01" is "fi")."""
    unaccented = "".join(char for char in word if char not in ACCENTS)
    folded = unicodedata.normalize("NFKD", unaccented)
    return "".join(char for char in folded if not unicodedata.combining(char))


def _is_letter(char: str) -> bool:
    return char.isalpha() or (bool(char) and char in ACCENTS)
