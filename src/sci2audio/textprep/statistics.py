# ruff: noqa: RUF001, RUF002, RUF003
# (minus signs, dashes, primes and math letters are what these rules are about)
"""Statistics read as words (TP-11, #67): operators, degrees of freedom, R², CI, OR.

The voice reads ordinary numbers well (D-54), but not the notation of a results section:
"<" and ">" are silent, the 34 of "t(34)" is dropped, "R2" is "R two" and "OR" is the word
"or". This step proposes one `replace` edit per piece of notation, whose reason quotes it as
printed; the numbers themselves stay digits for the voice (D-176).

- S1 (D-177): every comparison operator, ± and ∓ read as words ("p less than .05"). An
  author-year citation right after it, which the citations step removes, is no operand: the
  sign is judged on what follows it ("x ≤ (Smith, 2019) / Table" stays as printed, #2183).
- S2 (D-179): a df parenthesis after a test statistic read "of" ("t of 34", "F of 2 and 57").
- S3: R², η², ηp², ω², ε² read "squared" and χ² "chi-square"; with a plain 2, as PDFs give
  it, only before an operator or a df parenthesis.
- S4 (D-180): "CI" read "confidence interval" after a percentage or before a bracket, "="
  or ":"; a bracketed pair of numbers after it read "1.2 to 3.4", and so is each pair joined
  on by "and", "or" or a comma ("CIs [1, 3] and [2, 4]", D-450).
- S5 (D-181): "OR" before an operator read "odds ratio"; other statistic letters are left
  to the voice, which spells them.
- S6 (#796): the arrows of logic, which the voices do not read, read as words between two
  operands: "⇒" "implies", "⇐" "is implied by", "⇔" "if and only if"; so are their pieced
  forms ("=⇒", "⇐=", "⇐=⇒", #590) and the ASCII "=>" and "<=>". An arrow without an operand
  on its line before it, or without one after it (a list bullet, a figure label, only a
  citation that goes, negated or not: "A ⇒ ¬(Smith, 2019).", #1302), is left as printed, and
  so is one the text names ("where ⇒ marks", "The arrow ⇒ denotes", #867; "let
  ⇒ be", "the relation ⇒ holds", #1411); lowercase operands are read like any others ("ab ⇒
  ba", "training ⇒ inference"); code blocks are never read here. In a document that names a
  derivation, "⇒" between symbol strings reads "derives" and the starred "∗⇒" "derives in
  several steps" (#845).

The step's edits and its readings (`find_readings`), which the other steps learn of it through
the readings module (#1107), come from the same rules; so do the words it says for its signs
and names (`words`).
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Callable, Iterator, Mapping
from functools import cache, lru_cache, partial
from types import MappingProxyType

from sci2audio.core import Document, Edit
from sci2audio.textprep.acronyms import defines_short_form
from sci2audio.textprep.characters import ACCENTS, INVISIBLE, SOFT_HYPHEN
from sci2audio.textprep.charges import signs_read
from sci2audio.textprep.citations import WORDS as CITATION_WORDS
from sci2audio.textprep.citations import author_year_bracket
from sci2audio.textprep.dropped_signs import dropped_signs, ends_marked_symbol
from sci2audio.textprep.hyphens import (
    SKIPPED_KINDS,
    LineEndHyphenStep,
    kept_next_to_a_digit_or_mark,
)
from sci2audio.textprep.menu_paths import menu_joints
from sci2audio.textprep.notation import (
    ARROW_JOINS,
    BEFORE_CI_THING,
    CITATION_ITEM,
    CITATION_NUMBER,
    DF_OF_A_LOST_INDEX,
    DOUBLE_ARROW,
    LEFT_ARROW_TAIL,
    MAX_JOINED_INTERVALS,
    OVER_EN,
    TEST_STATISTIC,
    THEN_OPERATOR,
    WINDOW,
    Candidate,
    SilentMarks,
    empty_sets,
    fold,
    in_an_order,
    in_ascii_run,
    is_typed_prime,
    odds_ratios,
    padded,
    pick,
    silent_marks,
    squared,
    to_edits,
)
from sci2audio.textprep.readings import (
    BEFORE_CITATIONS,
    BlockView,
    Reading,
    Removed,
    SecondRun,
    Unread,
    Words,
    ending_at,
    readings_of,
    second_run,
    unread_in,
)
from sci2audio.textprep.statistics_de import (
    AFTER_PERCENT_DE,
    ARROWS_DE,
    ARTICLES_DE,
    CI_DE,
    DERIVATION_DE,
    DERIVES_DE,
    NAMED_AFTER_DE,
    NAMED_BEFORE_DE,
    OPERATORS_DE,
    WORDS_DE,
    find_statistics_de,
)
from sci2audio.textprep.steps import Category, Stage, StepContext, TextStep
from sci2audio.textprep.typed_formulas import ends_typed_mark
from sci2audio.textprep.wording import wording_for
from sci2audio.textprep.wordlists import units as unit_list

OPERATORS = {
    "=": "equals",
    "<": "less than",
    ">": "greater than",
    "≤": "less than or equal to",
    "⩽": "less than or equal to",
    "≦": "less than or equal to",
    "≥": "greater than or equal to",
    "⩾": "greater than or equal to",
    "≧": "greater than or equal to",
    "≠": "not equal to",
    # as a keyboard types them (#3032)
    ">=": "greater than or equal to",
    "<=": "less than or equal to",
    "!=": "not equal to",
    "==": "equals",
    "\u0338=": "not equal to",  # how PDFs give ≠: a combining long solidus, then "="
    "=\u0338": "not equal to",
    "±": "plus or minus",
    "∓": "minus or plus",
    "≪": "much less than",
    "≫": "much greater than",
    # sets and logic, on which both voices are silent (#2698); "element of" and not "in", so
    # that "x element of [0, 1]" is still told from "as shown in [1]" on a second run
    "∈": "element of",
    "∉": "not element of",
    "⊂": "subset of",
    "⊆": "subset of or equal to",
    # the rest of them (#3063)
    "⊃": "superset of",
    "⊇": "superset of or equal to",
    "⊄": "not subset of",
    "⊈": "not subset of or equal to",
    "⊊": "proper subset of",
    "⊋": "proper superset of",
    "∋": "contains",
    "∌": "does not contain",
    "≢": "not identical to",
    "≉": "not approximately equal to",
    "≰": "not less than or equal to",
    "≱": "not greater than or equal to",
    "≮": "not less than",
    "≯": "not greater than",
    "∪": "union",
    "∩": "intersected with",
    "∀": "for all",
    "∃": "there exists",
    "∄": "there does not exist",
    "∇": "nabla",
}
# a typed sign is no part of a longer run ("<=>", ">>=", "=="), and "n!= 6" may be a factorial
_TYPED = {
    ">=": r"(?<![<>=!-])>=(?![=>])",
    # after an arrow's own "=" it stands alone ("A \u21d0=<=3x")
    "<=": r"(?:(?<![<>=!-])|(?<=\u21d0=))<=(?![=>])",
    "!=": r"(?<=[ \u00a0])!=(?![=>])",
    # "A ==\u00acB": "\u00ac" is read " not" (#3101); so is the arrow in "A\u21d2== B" (#3122)
    "==": r"(?<=[ \u00a0\u21d2\u21d0\u21d4\u27f9\u27f8\u27fa])==(?=[ \u00a0\u00ac])",
}
_OPERATOR = re.compile(
    "|".join(_TYPED.get(key, re.escape(key)) for key in sorted(OPERATORS, key=len, reverse=True))
)
# a sign this step reads counts as a word next to another sign, since after the first run it
# is one ("x = ≤ 3" reads both, so a second run on the script finds nothing more)
_SIGNS = "".join(sorted({key[0] for key in OPERATORS if key not in _TYPED} | {"\u0338"}))
# maths symbols that stand for a quantity: increment, nabla, infinity, the empty set, angle
# brackets
# ("∆ = 0.88", "W = ⟨A, ⊕⟩", "⟨x⟩ = 1"; #132)
_QUANTITY_SIGNS = "∆∇∞∅∑∏¬⊤⊥∠△∂⋃⋂⨁⨂⋀⋁∮∄℘"
# signs the units step (#68) reads as words ("times", "approximately"), so they are words to
# this step on a second run too
_UNIT_SIGNS = "×≈~"
# an accent printed apart before its letter is that letter once the Unicode step joins them,
# and so are accents doubled before it: the step joins them or the last, and drops the ones
# before it, so a second run sees a letter ("A⇒¨¨A" is "A⇒Ä" then, #1913, #1350); a figure
# dash or an en dash before a number is a minus sign, which the numbers step reads "minus"
# (#1034, #2887)
_OPERAND = re.compile(
    r"[\w(\[{|\u2016\u2225\u222b\u2308\u230a√∛+\-−⟨"
    + _QUANTITY_SIGNS
    + _UNIT_SIGNS
    + re.escape(_SIGNS)
    + r"]|\.\d"
    r"|[" + "".join(ACCENTS) + r"]+[^\W\d_]|\u2012(?=\.?\d)|\u2013(?=[.,]?\d)"
    # an amount after its currency and a numbered item: "p = \u20ac5", "n = #3" (#2860, #2905)
    r"|[$\u00a3\u20ac\u00a5#]\d"
)
# a bracket after a comparison sign is compared, glued to it or not ("x >(a + b)"): it may
# be a citation the citations step removes, which a second run no longer sees (#1233)
_BRACKETS = "(["
_LOOK_ANGLE = 200  # characters looked through for the other bracket of "<(…)>", a short pair
_NEGATIONS = re.compile(r"(?:¬\s*)+")  # before an operand after an arrow: "⇒ ¬B", "⇒ ¬ ¬B"
# a numeric citation ("[1]", "[2, 6, 16]", D-171): after a negation sign the citations step
# removes it, so a second run sees nothing to negate there ("A ⇒ ¬.", #1246), unless a
# number is glued after it ("[1; 3],1") or it holds a German interval of decimals
_NUMERIC_CITATION = re.compile(
    rf"\[(?P<inside>\s*{CITATION_ITEM}(?:\s*[,;]\s*{CITATION_ITEM})*\s*)\](?![.,]?\d)"
)
_DECIMAL_COMMA = re.compile(r"\d,\d")
_LOOK_CITATION = 200  # characters looked through for the end of an author-year bracket
_WORD_AFTER = re.compile(r"\w+")
# a word of two letters or more, which the slashes step may join with a slash before it
_WORD_START = re.compile(r"[^\W\d_]{2}")
# what a second run sees after a removed citation that makes the arrow before it read: an
# arrow read as words, and in a document that names a derivation a starred one ("A ⇒ [1] ⇒
# B", "A⇒[1]∗⇒A", #1595)
_ARROW_AHEAD = re.compile(DOUBLE_ARROW)
_STARRED_ARROW_AHEAD = re.compile(f"[∗*]?(?:{DOUBLE_ARROW})")
_LEFT_OF_EQUALS = re.compile(
    r"[\w)\]}%°'′″|\u2609\u2016\u2225\u2309\u230b⟩\u0300-\u036f\u20d7ˆ¯˜"
    + _QUANTITY_SIGNS
    + _UNIT_SIGNS
    + re.escape(_SIGNS)
    + "]"
)

_EARTHS = re.compile(r"\d\s?[MR]\u2295\Z")  # "5 M\u2295 = 3 \u00d7 10\u00b2\u2075 kg" (#3056)

# S6 (#796): the double arrows of logic (`DOUBLE_ARROW`); an ASCII one after "<", ">" or "="
# ("==>", ">=>") is none (`in_ascii_run`)
ARROWS = {"⇒": "implies", "⇐": "is implied by", "⇔": "if and only if"}
# ... whatever its operands are ("ab ⇒ ba", "sin ⇒ cos", "training ⇒ inference"), unless the
# text names the arrow (#867): after a word that introduces a symbol ("where ⇒", "We write
# ⇒", "let ⇒ be", #1411) or a noun naming it ("The arrow ⇒", "the relation ⇒ holds", #1411)
# or before a verb that says what it stands for ("⇒ denotes", "⇒ is"); an article before it
# makes it a noun ("the ⇒"), but "This ⇒ the claim" in a proof note is "implies".
# Lowercase. A word list, not a test that tells a symbol string from a word, as ruled for #867
_NAMED_BEFORE = frozenset(
    {"where", "here", "let", "write", "writes", "wrote", "written", "arrow", "arrows", "symbol",
     "symbols", "sign", "signs", "notation", "relation", "relations", "operator", "operators",
     "denote", "denotes", "denoted", "by", "the", "an", "use", "uses", "used", "using"}
)  # fmt: skip
# a second arrow named in one breath with the first ("The symbols ⇒ and ⇔ are used.")
_NAMED_TOO = frozenset({"and", "or", "und", "oder"})
_NAMED_AFTER = frozenset(
    {"denotes", "denote", "marks", "mark", "stands", "stand", "means", "represents",
     "indicates", "is"}
)  # fmt: skip
# ... but where the document names a derivation, "⇒" between two symbol strings is a
# derivation step of a grammar (#845): "S ⇒ NP VP" derives, and the starred arrow, printed
# before it ("α ∗⇒ β", its closure), derives in several steps; elsewhere it keeps "implies"
DERIVES = {"⇒": "derives", "∗⇒": "derives in several steps"}
# what names a derivation: "derivation" in any word and any case ("derivations",
# "self-derivation", "DERIVATIONS"); not "derive", "derived" or "derives", which name any
# result or origin ("we derive the bound", "the name derives from Latin")
_DERIVATION = re.compile("derivation", re.IGNORECASE)
# what splits a word that a second run sees whole: a line-end hyphen, which the hyphens step
# joins or keeps, a soft hyphen and an invisible character, which the characters step drops
_SPLIT = re.compile("-\n|[" + re.escape("".join(sorted({*INVISIBLE, SOFT_HYPHEN}))) + "]")
_STARS = "∗*"  # the star of a starred arrow, glued before it
_SYMBOL_REACH = 2  # the words looked at on each side of an arrow for a symbol
# an arrow or an operator; the arrow first, so "=⇒" is one arrow and not "="
_SIGN = re.compile(f"(?P<arrow>{DOUBLE_ARROW})|{_OPERATOR.pattern}")
# what ends an operand before an arrow: not a sign this step reads, unless it was read (a sign
# left as printed would be read on a second run, where the arrow is a word after it)
_LEFT_OF_ARROW = re.compile(
    r"[\w)\]}%'′|\u2016\u2225\u2309\u230b⟩"
    + _QUANTITY_SIGNS
    + _UNIT_SIGNS
    + re.escape("".join(ACCENTS))
    + "]"
)
_LINE_BREAKS = frozenset("\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029")
_SPACE = re.compile(r"\s*")
_PRICE = re.compile(r"[$\u00a3\u20ac\u00a5]\d")  # "<$500" (#3087)
_NUMBER_START = re.compile(r"[−\u2013+-]?\.?\d")
_COMMA_START = re.compile(r"[−\u2013+-]?,\d")  # a German number after a sign: "p < ,05" (#2656)
# a minus sign the numbers step reads "minus" with a space or line break before its number
# (its N1, `numbers._MINUS`); glued to the number it starts one (`_NUMBER_START`)
_MINUS_READ = re.compile(r"[\u2212\u2012](?: |\n)\.?\d")
_TAG = re.compile(r"</?[A-Za-z][\w-]*(?:\s[^<>]*)?>")
_NUMBER = r"\d+(?:\.\d+)?"
_SIGNED = r"[−\u2013-]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)"

# S2: a test statistic, its df in a parenthesis (two numbers at most, or a chi-square's
# "1, N = 100"), then an operator
_DF_BRACKET = (
    r"(?P<paren>\(\s*(?P<a>" + _NUMBER + r")\s*"
    r"(?:,\s*(?:(?P<n>[Nn]\s*=\s*\d[\d,]*)|(?P<b>" + _NUMBER + r")))?\s*\))"
)
_DF = re.compile(TEST_STATISTIC + _DF_BRACKET + THEN_OPERATOR)
_DF_WORD = "of"  # its df read after this
# ... and set apart by a space, only before "=", so prose such as "t (34 s)" is not read
# (#1120, ruled by Colin on 26 Nov 2026)
_DF_SPACED = re.compile(TEST_STATISTIC + r"(?P<gap> )" + _DF_BRACKET + r"(?=\s*=)")


# S3: squared statistics
_SQUARED_NAMES = {
    "R": "R squared",
    "r": "r squared",
    "η": "eta squared",
    "ω": "omega squared",
    "ε": "epsilon squared",
    "χ": "chi-square",
}
_PARTIAL = "partial "  # before "eta squared" only
_CI_WORDS = ("confidence interval", "confidence intervals")
_ODDS_RATIO_WORDS = "odds ratio"
_EMPTY_SET_WORDS = "the empty set"
_SILENT_MARKS = SilentMarks(
    language="en",
    prime="prime",
    towards="to",
    double_prime="double prime",
    check="check mark",
    cross="cross",
    tilde="tilde",
    distributed="is distributed as",
    transposed="transposed",
    times="times",
    between={
        "∧": "and",
        "∨": "or",
        "∘": "composed with",
        "÷": "divided by",
        "≲": "less than or about",
        "≳": "greater than or about",
        "≃": "approximately equal to",
        "≅": "congruent to",
        "⊕": "circled plus",
        "⊗": "circled times",
        "⊙": "circled dot",
        "⊖": "circled minus",
        "◦": "composed with",
        "⋆": "star",
        "⊢": "proves",
        "⊨": "models",
        "∖": "without",
        "⊎": "disjoint union",
        "⊔": "square union",
        "⊓": "square intersection",
        "⋈": "joined with",
        "⋉": "semidirect product with",
        "⋊": "semidirect product with",
        "↦": "maps to",
        "⟼": "maps to",
        "≔": "is defined as",
        ":=": "is defined as",
        "≜": "is defined as",
        "≝": "is defined as",
        "≻": "succeeds",
        "≺": "precedes",
        "⪰": "succeeds or equals",
        "≽": "succeeds or equals",
        "⪯": "precedes or equals",
        "≼": "precedes or equals",
    },
    before={
        "¬": "not",
        "∑": "sum",
        "∏": "product",
        "⋃": "union",
        "⋂": "intersection",
        "⨁": "direct sum",
        "⨂": "tensor product",
        "⋀": "conjunction",
        "⋁": "disjunction",
        "∮": "contour integral",
    },
    over=OVER_EN,
    h_bar="h-bar",
    powers={"²": "squared", "³": "cubed", "^": "to the power of"},
)
_SQUARED_WORDS = frozenset({*_SQUARED_NAMES.values(), _PARTIAL + _SQUARED_NAMES["η"]})
_WORDS = Words(
    signs=MappingProxyType(OPERATORS),
    arrows=MappingProxyType(ARROWS),
    names=_SQUARED_WORDS | {*_CI_WORDS, _ODDS_RATIO_WORDS},
    squared=_SQUARED_WORDS,
    joined=frozenset(said for said in DERIVES.values() if " " in said),
    before_number=frozenset({_DF_WORD}),
)

# S4: confidence intervals; a "CI" a hyphen joins to a word opens a compound ("CI-based"),
# left as printed (#2039)
_CI = re.compile(r"(?<![\w′'])CI(?P<plural>s)?(?![\w′']|-[^\W\d_])")
# a closing bracket may stand between: the interval rule removes it ("[1, 3]% CI")
_AFTER_PERCENT = re.compile(r"\d[\])]?\s?%\s*\Z")
_INTERVAL = re.compile(
    r"\s*(?:[=:]\s*)?(?P<open>[\[(]\s*)(?P<a>" + _SIGNED + r")(?P<sep>\s*[,;]\s*)"
    r"(?P<b>" + _SIGNED + r")(?P<close>\s*[\])])(?!\s?[\u00bc-\u00be\u2150-\u215e])"
)
_SENTENCE_STOP = re.compile(r"[.!?](?!\d)")
_JOIN = re.compile(r"\s*(?:,\s*)?(?:and|or)(?=[\s\[(])|\s*,")  # "[1, 3] and [2, 4]"


class StatisticsStep(TextStep):
    """Read statistical notation as words; one edit per piece of notation."""

    id = "statistics"
    languages = ("en", "de")
    category = Category.NUMBERS_AND_UNITS
    stage = Stage.INLINE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        run = second_run(self.id, document, context)
        find = partial(
            _found,
            language=context.language,
            derivation=names_derivation(run),
            links=Category.LINKS not in context.switched_off,
        )
        hyphens_on = LineEndHyphenStep.category not in context.switched_off
        edits = []
        # an accent dropped after a unit or a power read as words ("5 m\u00b8 = 3" as "5
        # metres = 3") is gone on a second run, so it hides no sign on the first (#1333)
        for view in run.blocks_with_powers():
            if not view.block.text:
                continue
            index = view.index
            said = _abbreviations_read(view, context.language)
            cis = _cis_after_a_percentage(view, context.language)
            # the line-end hyphens step leaves a formula, a table or code as printed (#2153)
            line_ends = hyphens_on and view.block.kind not in SKIPPED_KINDS
            rules = partial(find, abbreviations=said, after_percent=cis, line_ends=line_ends)
            operands = _after_removals(view, context.language, rules)
            brackets = _brackets_after_ki(view) if _is_german(context.language) else None
            candidates = rules(view.read, operands=operands, brackets=brackets)
            for pieces in view.pieces(
                lambda _, index=index, candidates=candidates: to_edits(index, candidates, self.id)
            ):
                # the runner settles each piece alone: one set aside beside a link would
                # leave the others read, where the text without the hidden run, whose match
                # is whole, has it all set aside (#567); the links step runs before this one
                # and wins over it
                if len(pieces) > 1 and view.takes("links", pieces):
                    continue
                edits += pieces
        return edits


def _after_removals(
    view: BlockView, language: str, rules: Callable[[str], list[Candidate]]
) -> dict[int, bool]:
    """Whether a comparison has a right operand where a removal changes its neighbour.

    Use the same removals as the other steps, including nested brackets and ranges.
    Keep the edit on the original sign. Only the step can consult the citation guess,
    since the guess itself asks this step's standalone readings.
    """
    if not _OPERATOR.search(view.read):
        return {}
    past = view.through("operands")
    if past.read == view.read:
        return {}
    plain = fold(past.read)
    kept = past.kept
    original = {printed: pos for pos, printed in enumerate(view.kept)}
    result = {}
    spoken = None
    for sign in _SIGN.finditer(plain):
        if sign["arrow"]:
            continue
        last = original.get(kept[sign.end() - 1])
        if last is None:
            continue
        end = last + 1
        at = _SPACE.match(plain, sign.end()).end()  # type: ignore[union-attr]
        next_at = original.get(kept[at])
        if next_at is None or not view.read[end:next_at].strip():
            continue
        # the links step leaves no stop after a bracket that ends in one: "= (Lee in Vorb.) LINK.
        # Die" is "= Die" (#3101); one right after the bracket stays: "= (Lee, o. J.). Die"
        gone = view.read[end:next_at].rstrip()
        if plain[at : at + 1] == "." and ".)" in gone and not gone.endswith(")"):
            at = _SPACE.match(plain, at + 1).end()  # type: ignore[union-attr]
        # A join before a retained bracket counts just as in the original text.
        if _join_word_goes(plain, sign.end(), None, language):
            result[end] = True
        elif plain[at : at + 1] == "/":
            result[end] = _operand_after_slash(plain, at, language)
        elif (arrow := _SIGN.match(plain, at)) and arrow["arrow"]:
            # The closing bracket may be the arrow's left operand. Only an arrow
            # actually read there leaves a word after the comparison (#2290).
            if spoken is None:
                spoken = rules(view.read)
            # an arrow in ASCII starts with a sign, an operand read or not ("\u2264 <=>")
            result[end] = _operand_at(plain, at, language) or any(
                c.start <= next_at < c.end for c in spoken
            )
        else:
            result[end] = _operand_at(plain, at, language)
    return result


def _abbreviations_read(view: BlockView, language: str) -> tuple[Reading, ...] | None:
    """The abbreviations the abbreviations step reads in the block, placed in the text this
    step reads, where the two texts differ: this step reads without the accents the clean-up
    drops, which may glue an abbreviation to the word before it ("AA¨e.g." is "AAe.g.",
    whose "e.g." the abbreviations step reads after the accent, #1742). None where the texts
    are the same, so the rules ask the abbreviations step in the text itself."""
    theirs = view.through("abbreviations")
    if theirs.read == view.read:
        return None
    at = {printed: position for position, printed in enumerate(view.kept)}
    kept = theirs.kept
    placed = []
    for reading in readings_of(BEFORE_CITATIONS, theirs.read, _language_of(language)):
        start = at.get(kept[reading.start])
        last = at.get(kept[reading.end - 1]) if reading.end > reading.start else None
        if start is not None and last is not None:
            placed.append(Reading(start, last + 1, reading.words, reading.category))
    return tuple(placed)


def _cis_after_a_percentage(view: BlockView, language: str) -> frozenset[int] | None:
    """Where a "CI" (German "KI") stands after a percentage in the text this step reads,
    judged without the citations the citations step removes, as a second run reads it ("95%
    (Smith, 2019) CI" is "95% CI" then, #1423, #1983). None where no citation goes, so the
    rules judge the text itself."""
    german = _is_german(language)
    ci, after_percent = (CI_DE, AFTER_PERCENT_DE) if german else (_CI, _AFTER_PERCENT)
    cited = view.through("citations")
    if cited.read == view.read:
        return None
    at = {printed: position for position, printed in enumerate(view.kept)}
    kept = cited.kept
    plain = fold(cited.read)
    found = set()
    for match in ci.finditer(plain):
        start = match.start()
        if after_percent.search(plain, max(0, start - WINDOW), start):
            position = at.get(kept[start])
            if position is not None:
                found.add(position)
    return frozenset(found)


def _brackets_after_ki(view: BlockView) -> dict[int, int]:
    """Where the bracket or colon stands that follows a German "KI" once the citations between
    go, by the end of the "KI": a second run sees "KI (Müller, 2019) [0; 1]" as "KI [0; 1]", a
    confidence interval (#2795)."""
    cited = view.through("citations")
    if cited.read == view.read:
        return {}
    at = {printed: position for position, printed in enumerate(view.kept)}
    kept = cited.kept
    plain = fold(cited.read)
    found = {}
    for match in CI_DE.finditer(plain):
        bracket = _SPACE.match(plain, match.end()).end()  # type: ignore[union-attr]
        last = at.get(kept[match.end() - 1])
        ahead = at.get(kept[bracket])
        if (
            last is not None
            and ahead is not None
            and plain[bracket : bracket + 1] in ("[", "(", ":")
        ):
            found[last + 1] = ahead
    return found


def _language_of(language: str) -> str:
    return "de" if _is_german(language) else "en"


def _is_german(language: str) -> bool:
    return language.split("-", 1)[0].lower() == "de"


def names_derivation(run: SecondRun) -> bool:
    """True if a block the step reads names a derivation ("derivation", "Ableitung", in any
    word and any case): the signal, for the whole document, that "⇒" between symbol strings
    is a derivation step (#845). The block is searched as a second run reads it: without the
    hidden runs the furniture step removes, its maths letters plain, and a word split at a
    line end, by a soft hyphen or an invisible character joined, so both runs see the same
    signal."""
    pattern = DERIVATION_DE if _is_german(run.context.language) else _DERIVATION
    return any(
        pattern.search(_SPLIT.sub("", fold(view.through("derivation").read)))
        for view in run.blocks()
    )


def find_readings(text: str, language: str) -> list[Reading]:
    """The step's readings in `text`, one per edit it makes there, in text order: the rules
    of this module, which the step's edits and every other step's questions both come from.
    A reading is the edit's span and words, without the reason the step's report gives."""
    return [
        Reading(c.start, c.end, c.replacement, StatisticsStep.category)
        for c in _found(text, language)
    ]


def words(language: str) -> Words:
    """The words the step says for its signs, its arrows and the notation it reads by name."""
    return WORDS_DE if _is_german(language) else _WORDS


def _found(
    text: str,
    language: str,
    derivation: bool = False,
    abbreviations: tuple[Reading, ...] | None = None,
    links: bool = True,
    after_percent: frozenset[int] | None = None,
    line_ends: bool = True,
    operands: Mapping[int, bool] | None = None,
    brackets: Mapping[int, int] | None = None,
) -> list[Candidate]:
    """The step's edits for one block's text; with `derivation`, in a document that names a
    derivation (`names_derivation`), and with `abbreviations`, the abbreviations read in the text
    where they are not those found in it (`_abbreviations_read`); without `links`, in a job that
    keeps its links, no sign is judged past a link after its white space (`_seen_after_sign`); with
    `after_percent`, where a "CI" or "KI" stands after a percentage once the citations go
    (`_cis_after_a_percentage`); with `line_ends`, in a block whose line-end hyphens that step
    reaches (`_number_past_line_end`); with `brackets`, the bracket or colon after a German "KI"
    once the citations go (`_brackets_after_ki`). Readings asked of the step (`find_readings`) know
    no document, read every arrow as one of logic, judge "CI" in the text as printed and a line-end
    hyphen as in a paragraph."""
    if _is_german(language):
        return _german(
            text,
            DERIVES_DE if derivation else None,
            abbreviations,
            links,
            after_percent,
            line_ends,
            operands,
            brackets,
        )
    return _english(
        text,
        DERIVES if derivation else None,
        abbreviations,
        links,
        after_percent,
        line_ends,
        operands,
    )


def _german(
    text: str,
    derives: Mapping[str, str] | None = None,
    abbreviations: tuple[Reading, ...] | None = None,
    links: bool = True,
    after_percent: frozenset[int] | None = None,
    line_ends: bool = True,
    operands: Mapping[int, bool] | None = None,
    brackets: Mapping[int, int] | None = None,
) -> list[Candidate]:
    """The German statistics edits (statistics_de.py, #130) for one block's text."""
    plain = fold(text)
    return pick(
        [
            *find_statistics_de(text, plain, after_percent, brackets),
            *_operators(
                text,
                plain,
                OPERATORS_DE,
                ARROWS_DE,
                word_stop=True,
                language="de",
                derives=derives,
                abbreviations=abbreviations,
                links=links,
                line_ends=line_ends,
                operands=operands,
            ),
        ]
    )


def _english(
    text: str,
    derives: Mapping[str, str] | None = None,
    abbreviations: tuple[Reading, ...] | None = None,
    links: bool = True,
    after_percent: frozenset[int] | None = None,
    line_ends: bool = True,
    operands: Mapping[int, bool] | None = None,
) -> list[Candidate]:
    """The statistics edits for one block's text, without overlap, in text order."""
    plain = fold(text)
    return pick(
        [
            *_degrees_of_freedom(text, plain),
            *squared(text, plain, _SQUARED_NAMES, _PARTIAL),
            *_confidence_intervals(text, plain, after_percent),
            *_ages(plain),
            *odds_ratios(plain, _ODDS_RATIO_WORDS),
            *empty_sets(plain, _EMPTY_SET_WORDS),
            *silent_marks(plain, _SILENT_MARKS),
            *dropped_signs(plain, "en"),
            *_operators(
                text,
                plain,
                derives=derives,
                abbreviations=abbreviations,
                links=links,
                line_ends=line_ends,
                operands=operands,
            ),
        ]
    )


# people by their age: "512 were >65 yrs" (#2786)
_AGES = re.compile(
    r"\b(?:was|were|is|are|and|or|aged|age|patients|people|persons|participants|children|women|men)\s"
    r"(?:\d[\d,]*\s(?:\([^()]{1,12}\)\s)?)?"
    r"(?P<all>(?P<sign>[<>])\s?)(?=\d{1,3}\s?(?:years?|yrs?\.?)(?!\w))"
)


def _ages(plain: str) -> list[Candidate]:
    return [
        Candidate(
            *match.span("all"),
            "under " if match["sign"] == "<" else "over ",
            f'"{match["sign"]}" before an age',
        )
        for match in _AGES.finditer(plain)
    ]


def _degrees_of_freedom(text: str, plain: str) -> list[Candidate]:
    found = []
    for match in (
        *_DF.finditer(plain),
        *_DF_SPACED.finditer(plain),
        *DF_OF_A_LOST_INDEX.finditer(plain),
    ):
        start, end = match.span("paren")
        if match.groupdict().get("gap"):
            start = match.start("gap")  # "t (34)" reads "t of 34", one space
        if match["n"]:
            n = re.sub(r"\s*=\s*", " equals ", match["n"])
            words = f" {_DF_WORD} {match['a']}, {n}"
        elif match["b"]:
            words = f" {_DF_WORD} {match['a']} and {match['b']}"
        else:
            words = f" {_DF_WORD} {match['a']}"
        printed = text[start:end]
        found.append(
            Candidate(
                start,
                end,
                words,
                f'degrees of freedom "{printed}" read as "{words.strip()}"',
            )
        )
    return found


def _confidence_intervals(
    text: str, plain: str, after_percent: frozenset[int] | None = None
) -> list[Candidate]:
    found = []
    for match, intervals in _ci_runs(plain, after_percent):
        start, end = match.span()
        words = _CI_WORDS[1] if match["plural"] else _CI_WORDS[0]
        reading = padded(text, start, end, words)  # "95%CI[1, 3]": not "95%confidence"
        if plain[start - 1 : start] in ("<", ">"):
            # "<CI=": no space after the sign, which would have it read on a second run but
            # not on the first, where a letter follows it (#253)
            reading = reading.lstrip()
        if _SENTENCE_STOP.match(plain, end):
            reading = reading.rstrip()  # "50% CI." is no "confidence interval ." (#1423)
        found.append(Candidate(start, end, reading, f'"{text[start:end]}" read as "{words}"'))
        for interval in intervals:
            found += _interval(text, plain, interval)
    return found


def _ci_runs(
    plain: str, after_percent: frozenset[int] | None = None
) -> Iterator[tuple[re.Match[str], list[re.Match[str]]]]:
    """Each "CI" read as words, with the intervals read after it: the bracketed pair right
    after it, then each pair joined on by "and", "or" or a comma ("CIs [1, 3] and [2, 4]",
    #151, D-450), at most `MAX_JOINED_INTERVALS` in all. `after_percent`, where given, says
    which "CI" stands after a percentage; otherwise the text before it does."""
    for match in _CI.finditer(plain):
        start, end = match.span()
        if after_percent is None:
            percent = bool(_AFTER_PERCENT.search(plain, max(0, start - WINDOW), start))
        else:
            percent = start in after_percent
        if not percent and (
            not BEFORE_CI_THING.match(plain, end) or defines_short_form(plain, start, "en")
        ):
            continue
        intervals = []
        interval = _INTERVAL.match(plain, end)
        while interval is not None and len(intervals) < MAX_JOINED_INTERVALS:
            intervals.append(interval)
            joined = _JOIN.match(plain, interval.end())
            interval = _INTERVAL.match(plain, joined.end()) if joined else None
        yield match, intervals


def _interval(text: str, plain: str, interval: re.Match[str]) -> list[Candidate]:
    """The bracket of an interval left out and its comma read "to"."""
    printed = text[interval.start("open") : interval.end("close")]
    about = f'confidence interval "{printed}" read as "{interval["a"]} to {interval["b"]}"'
    sep_start, sep_end = interval.span("sep")
    close_start, close_end = interval.span("close")
    # a word glued after the bracket ("[1, 3]of") keeps a space from the number
    glued = close_end < len(plain) and plain[close_end].isalnum()
    return [
        Candidate(*interval.span("open"), "", f"{about}: bracket not read"),
        Candidate(sep_start, sep_end, " to ", f'{about}: "," read as "to"'),
        Candidate(close_start, close_end, " " if glued else "", f"{about}: bracket not read"),
    ]


# a word's history: "PIE *ph\u2082t\u1e17r > Lat. pater" is no comparison (#3049)
_BECOMES = {
    "en": {">": "becomes", "<": "from"},
    "de": {">": "wird zu", "<": "aus"},
}
# ... and "*p < 0.05" is a legend's star
_STARRED_FORM = re.compile(r"(?<![\w*])\*[^\W\d_][^\s*<>\d]+\s?\Z")
_A_WORD = re.compile(r"\s?\*?[^\W\d_]{2}")
_LANGUAGE_NAMED = re.compile(
    r"\s?(?:(?:Lat|Eng|Gk|Skt|Ger|Fr|Goth|Gmc|Sp|Ital|lat|griech|dt|frz|engl|got|ahd|mhd|nhd|idg|germ|span|ital|port|rum|kat)\."
    r"|PIE|PGmc|OE|ME|OHG|MHG|OFr|VL|(?:Old|Middle|Proto|Vulgar)[ -][A-Z]\w+|Latin|Greek|\*)"
    r"[ \u00a0]?\*?[^\W\d_]"
)


def _of_a_word_history(plain: str, start: int, end: int) -> bool:
    """True if a reconstructed form, "*wer", or a language stands beside the "<" or ">"."""
    if _LANGUAGE_NAMED.match(plain, end):
        return True
    starred = _STARRED_FORM.search(plain, max(0, start - 30), start)
    return starred is not None and _A_WORD.match(plain, end) is not None


def _operators(
    text: str,
    plain: str,
    said: Mapping[str, str] = OPERATORS,
    arrows: Mapping[str, str] = ARROWS,
    *,
    word_stop: bool = False,
    language: str = "en",
    derives: Mapping[str, str] | None = None,
    abbreviations: tuple[Reading, ...] | None = None,
    links: bool = True,
    line_ends: bool = True,
    operands: Mapping[int, bool] | None = None,
) -> list[Candidate]:
    """The comparison signs and the arrows of logic (S6) read as words. With `word_stop`
    (German), "=" needs nothing on its left: after "Jh.=1" (#130), a footnote's "=1" (#212)
    or a removed link or citation (#101) a second run sees a word, a full stop or the block
    start there. In both languages an abbreviation the abbreviations step reads with its full
    stop ends an operand, as its words do on a second run ("e.g.=1", "Jh.⇒1", #924, #972).
    With `derives`, in a document that names a derivation, "⇒" and the starred "∗⇒"
    between symbol strings read those words (#845). `abbreviations` are the abbreviations
    read in the text where they are not those found in it (`_abbreviations_read`). Without
    `links` no link after a sign's white space is looked past (`_seen_after_sign`), nor one
    ending before an English "=" (`_before_link`). With `line_ends` a "-" after a sign at a
    line end is judged as the line-end hyphens step leaves it (`_number_past_line_end`)."""
    menus = menu_joints(plain)
    found = [
        Candidate(start, end, ", ", f'"{plain[start:end].strip()}" between menus read as a pause')
        for start, end in menus
    ]
    tags = [m.span() for m in _TAG.finditer(plain)]  # in text order, never overlapping
    tag_starts = [a for a, _ in tags]
    taken = 0  # where the last operator's span ended: two signs never share the space between
    read_end = -1  # where the last sign read as words ended: it is a word for the next sign
    named_end = -1  # where the last arrow named in prose ended
    derived_end = -1  # where the last arrow read as a derivation step ended
    # the citation guess asks this step's readings, so only the links step's removals are
    # looked past here; a join word a citation takes along is `_join_word_goes`'s
    removed = Removed(plain, language, citations=False) if links else None
    links_at: dict[int, int] | None = None  # the links step's removals, by start, when needed
    for match in _SIGN.finditer(plain):
        op = match.group()
        start, end = match.span()
        if any(first <= start < last for first, last in menus):
            continue
        inside = bisect.bisect_right(tag_starts, start) - 1
        if inside >= 0 and start < tags[inside][1]:
            continue  # "<i>", "</sup>": markup left in the text, not a comparison
        before = plain[start - 1] if start and start != read_end else ""
        left = _left_end(plain, start)
        seen = _seen_after_sign(plain, end, removed)
        # a join word that goes leaves the one after the removal, a word to a second run
        # however the first is printed ("x = & [1] and" is "x = and", #1896)
        joined = _join_word_goes(plain, end, removed, language)
        cut = seen is not plain or joined
        after = seen[end] if end < len(seen) else ""
        right_start = _SPACE.match(seen, end).end()  # type: ignore[union-attr]
        if match["arrow"]:
            if in_ascii_run(plain, start, op):
                continue  # "==>", ">=>": no arrow of logic
            arrow = _one_arrow(op)
            # in a derivation the star glued before "⇒" is the arrow's ("α ∗⇒ β"); elsewhere
            # it ends no operand, and the arrow stays as printed
            starred = derives is not None and arrow == "⇒" and _starred(plain, start)
            if starred:
                start -= 1
                left = _left_end(plain, start)
            # a negated operand too: "A ⇒ ¬B", but a negation sign with nothing to negate is
            # no operand ("A ⇒ ¬.", #853), nor is a citation that goes ("A ⇒ [1].", #1302)
            if not (
                joined or _operand_after_arrow(seen, right_start, language, derives is not None)
            ):
                continue
            # an abbreviation read as words ends an operand: a second run sees its words
            read_abbreviation = (
                _abbreviation_before(plain, left, language, abbreviations)
                if _LINE_BREAKS.isdisjoint(plain[left:start])
                else None
            )
            if read_abbreviation is None and not _operand_before_arrow(
                plain, left, start, read_end, word_stop
            ):
                continue  # a list bullet, an arrow at a line start: no sentence word
            if left != read_end and _named_in_prose(
                seen,
                left,
                right_start,
                said_before=None if read_abbreviation is None else read_abbreviation[1],
                language=language,
                named_end=named_end,
                joined=joined,
            ):
                named_end = end
                continue  # "where ⇒ marks", "The arrow ⇒ denotes": the symbol itself
            words = arrows[arrow]
            # the symbol strings are judged on the words a second run sees beside the arrow,
            # so a starred arrow left as printed stays so then ("e.g. ∗⇒ x", "S ∗⇒[1] NP")
            if (
                derives is not None
                and arrow == "⇒"
                and _derivation_step(
                    seen,
                    left,
                    start,
                    right_start,
                    derived_end,
                    said_before=read_abbreviation,
                    # a numeric citation between goes, so the sign read before it is beside
                    # the arrow on a second run ("A⇒[1]∗⇒A", #1595)
                    read_before=(
                        found[-1].start
                        if found and read_end in (left, _before_citations(plain, left, language))
                        else None
                    ),
                    language=language,
                )
            ):
                words = derives["∗⇒" if starred else "⇒"]
                derived_end = end
            elif starred:
                continue  # "the relation ∗⇒ holds", "let ∗⇒ be": as printed, as in any document
            span = _span(plain, left, start, end, right_start, taken, word_stop, cut)
            span_start, span_end = span
            taken, read_end = span_end, end
            found.append(
                Candidate(
                    span_start,
                    span_end,
                    padded(text, span_start, span_end, words),
                    f'"{text[start:end]}" read as "{words}"',
                )
            )
            continue
        # an English "=" glued before a minus sign the numbers step reads apart from its
        # number is no arrow: a second run sees "A=minus 3" and reads "equals" there, so the
        # first does too (#1010)
        minus_read = op == "=" and language == "en" and bool(_MINUS_READ.match(seen, end))
        # a link glued after the sign goes, after which a second run finds the sign before
        # what follows the link ("x <siehe https://x.org 3" as "x < 3", #1833)
        if links_at is None and not cut and after.strip():
            links_at = dict(unread_in(Unread.LINKS, plain, language))
        past = links_at.get(end, end) if links_at and not cut else end
        if past != end:
            after = plain[past] if past < len(plain) else ""
        operand_at = _SPACE.match(seen, past).end()  # type: ignore[union-attr]
        # a link that took the number before a unit sign ("= https://x.org/daten.⏎95 %-KI",
        # D-170) leaves the sign, which the units step reads after the printed number, so a
        # second run sees its word after a German "=" (#2092)
        link_end = removed.past(end)[0] if removed is not None and seen is not plain else past
        unit_read = (
            op == "="
            and word_stop
            and link_end != end
            and plain[link_end - 1].isdecimal()
            and _unit_sign(language).match(seen, operand_at) is not None
        )
        if operands is not None and end in operands:
            cut = True
            has_operand = operands[end]
        else:
            has_operand = _operand_after_sign(seen, operand_at, language)
        if not (joined or minus_read or unit_read or has_operand):
            continue
        if op in "<>=" and (
            (before in ARROW_JOINS and not LEFT_ARROW_TAIL.search(plain, max(0, start - 16), start))
            or (after and after in "<>=")
            or (_arrow_after(seen, end, line_ends) and not minus_read)
        ):
            continue
        if op == "=" and plain[:start].rstrip().endswith(":="):
            continue  # "A := = B": read, its word would be what ":=" defines on a second run
        # German (`word_stop`) reads "=" whatever comes before it: what comes before can be
        # a link, a citation or a sentence that another step removes, so a second run would
        # see "=" at the block start or after a full stop (#101); "Jh.=1" is read too (#130)
        # a sign read just before is a word ("A ⇒ = 3" reads "A implies equals 3")
        if op == "=" and not word_stop:
            # where what is before the sign is no operand, a link the links step removes may
            # end there: a second run sees what stands before the link ("4×https://a.org/x¸ =
            # 3" is "4 times = 3" then, #1989); a link ending in an operand keeps its reading
            judged: int | None = left
            while judged is not None and not _operand_before_equals(
                plain, judged, read_end, language, abbreviations
            ):
                if links_at is None and links:
                    links_at = dict(unread_in(Unread.LINKS, plain, language))
                judged = _before_link(plain, judged, links_at) if links and links_at else None
            if judged is None:
                continue
        if op in "<>" and not (
            after.isspace()
            or after in _SIGNS + _UNIT_SIGNS + _BRACKETS
            or _starts_number(seen, past)
            or _PRICE.match(seen, past)
            or (word_stop and _COMMA_START.match(seen, past))
            or _number_past_line_end(seen, past, line_ends)
        ):
            continue  # "a<b" or "<i>": not a comparison anyone reads aloud
        if op in "<>" and _angle_pair(plain, start, op):
            continue  # "<(1, 2)>", "Array<[string, number]>": angle brackets, no comparison
        span_start, span_end = _span(plain, left, start, end, right_start, taken, word_stop, cut)
        taken, read_end = span_end, end
        words = in_an_order(plain, start, said[op], language)
        if op in "<>" and _of_a_word_history(plain, start, end):
            words = _BECOMES[language][op]
        # no space goes before a comma but one that starts a number: "p<,05" (#2656)
        apart = " " if word_stop and plain[span_end : span_end + 1] == "," else ""
        found.append(
            Candidate(
                span_start,
                span_end,
                padded(text, span_start, span_end, words) + apart,
                f'"{text[start:end]}" read as "{words}"',
            )
        )
    return found


@cache
def _unit_sign(language: str) -> re.Pattern[str]:
    """The units step's printed units that are no operand here ("%", "‰", "€", "°C"), from its
    own list, each with no word going on after it, as that step reads them (#2092)."""
    listed = unit_list(language)
    forms = sorted(
        {form for unit in listed.units for form in unit.printed if not _OPERAND.match(form)}
        if listed
        else (),
        key=len,
        reverse=True,
    )
    return re.compile(f"(?:{'|'.join(map(re.escape, forms))})(?!\\w)" if forms else "(?!)")


@lru_cache(maxsize=8)
def _charge_ends(plain: str) -> frozenset[int]:
    """Where the charges and the like of `plain` end, found once for all its "="."""
    return frozenset(sign.end for sign in signs_read(plain))


def _operand_before_equals(
    plain: str,
    left: int,
    read_end: int,
    language: str,
    abbreviations: tuple[Reading, ...] | None,
) -> bool:
    """True if what ends at `left` is an operand an English "=" is read after: a word, a
    closing bracket, a sign, a sign read as words just before or an abbreviation read with
    its full stop."""
    return (
        left == read_end
        or bool(left and _LEFT_OF_EQUALS.match(plain[left - 1]))
        or is_typed_prime(plain, left - 1)
        or _EARTHS.search(plain, max(0, left - 4), left) is not None
        or _read_abbreviation_before(plain, left, language, abbreviations)
        # "Ca\u00b2\u207a = 5": a charge is read as words, so a second run sees a word there (#2736)
        or left in _charge_ends(plain)
        or ends_marked_symbol(plain, left)
        or ends_typed_mark(plain, left)
    )


def _before_link(plain: str, left: int, links: Mapping[int, int]) -> int | None:
    """Where the text before the link the links step removes ending at `left` (its white
    space aside) ends without its own white space, or None where no such link ends there."""
    for start, end in links.items():
        if start < left and _left_end(plain, end) == left:
            return _left_end(plain, start)
    return None


def _angle_pair(plain: str, at: int, sign: str) -> bool:
    """True if the "<" at `at` is glued to a bracket whose closing bracket a ">" follows, or
    the ">" at `at` follows the closing bracket of one a "<" is glued to: a pair of angle
    brackets around a bracket ("<(1, 2)>", "Array<[string, number]>"), whose two signs stay as
    printed (#1233)."""
    step, edge = (1, at + 1) if sign == "<" else (-1, at - 1)
    if not 0 <= edge < len(plain):
        return False
    opening = plain[edge]
    pairs = {"(": ")", "[": "]"} if sign == "<" else {")": "(", "]": "["}
    if opening not in pairs:
        return False
    depth, position = 0, edge
    while 0 <= position < len(plain) and abs(position - edge) <= _LOOK_ANGLE:
        char = plain[position]
        if char == opening:
            depth += 1
        elif char == pairs[opening]:
            depth -= 1
            if depth == 0:
                beyond = position + step
                return 0 <= beyond < len(plain) and plain[beyond] == (">" if sign == "<" else "<")
        position += step
    return False


# a join word after the white space after a sign, by language: the citations step's own
# words, read from its table and not asked of its readings, which ask this step's (#1874)
_JOIN_WORDS = MappingProxyType(
    {
        language: re.compile(rf"\s+(?:{words.join_words})(?!\w)", re.IGNORECASE)
        for language, words in CITATION_WORDS.items()
    }
)


def _join_word_goes(plain: str, end: int, removed: Removed | None, language: str) -> bool:
    """True if a join word stands after the white space after the sign ending at `end`, and
    a bracket or a link the links step removes after it: the citations step removes a
    citation between two join words with the white space and the join word before it, and
    so the join word before a link there (#628), so "x = and (Smith, 2019) and y" and "x =
    and https://x.org (Lee, 2019) and y" are "x = and y" on a second run (#1853). A second
    run finds a join word after the sign either way, so the sign is judged as printed; only
    its reading keeps clear of that white space. Where the bracket holds no citation that
    goes, the white space stays all the same."""
    join = _JOIN_WORDS[_language_of(language)].match(plain, end)
    if join is None:
        return False
    at = _SPACE.match(plain, join.end()).end()  # type: ignore[union-attr]
    if at < len(plain) and plain[at] in _BRACKETS:
        return True
    return removed is not None and removed.left(join.end())[0] != join.end()


def _span(
    plain: str,
    left: int,
    start: int,
    end: int,
    right_start: int,
    taken: int,
    word_stop: bool,
    cut: bool = False,
) -> tuple[int, int]:
    """The span a sign's reading replaces: the sign and the white space around it. With
    `word_stop` (German) the white space next to the sign stays where it is: the step that
    removes a link, a citation or a sentence beside it may take that space along, and the
    sign's reading must not be set aside for it (#101). In English the white space before a
    bracket after the sign stays too, as the citations step takes it along with a citation
    it removes there ("3x > (Smith, 2019) 2x", #1233), and so does the white space a removal
    right after the sign takes along with the words before its citation or link (`cut`,
    `_join_word_goes`, `_seen_after_sign`, #1853). White space that opens the text stays: a
    note's opens it once its printed mark is left out, and its hint needs that space ("2 <0.5
    mm" is "Footnote 2. less than 0.5 millimetres", #2545)."""
    span_start, span_end = max(left, taken), right_start
    if word_stop:
        if left < start:
            span_start = max(start, taken)
        if right_start > end:
            span_end = end
    else:
        if not left:
            span_start = max(start, taken)
        if cut or plain[right_start : right_start + 1] in _BRACKETS:
            span_end = end
    return span_start, span_end


def _seen_after_sign(plain: str, end: int, removed: Removed | None) -> str:
    """`plain` as a second run sees it after the sign ending at `end` where the links step
    removes a link after the white space after the sign together with that white space and
    the words before the link ("x = https://x.org y" is "x = y", "x = and https://x.org and
    y" is "x = and y", #1853), or `plain` itself. A bracket right after the white space is
    judged as printed (#1233), and a link glued to the sign as `_operators` finds it
    (#1833)."""
    if removed is None or not plain[end : end + 1].isspace():
        return plain
    at = _SPACE.match(plain, end).end()  # type: ignore[union-attr]
    if at < len(plain) and plain[at] in _BRACKETS:
        return plain
    return removed.seen_after(end)


def _one_arrow(glyphs: str) -> str:
    """The arrow a printed run stands for: "⇐=⇒" and "<=>" are "⇔", "=⇒" and "=>" "⇒"."""
    if glyphs in ("⇔", "⟺", "<=>") or (glyphs[0] == "⇐" and glyphs[-1] == "⇒"):
        return "⇔"
    return "⇒" if glyphs[-1] in "⇒⟹>" else "⇐"


def _starred(plain: str, start: int) -> bool:
    """True if a star is glued before the arrow at `start` and not to a word before it ("α
    ∗⇒ β", "p(S ∗⇒ w)", "∗⇒[1]∗⇒ w", whose citation a second run no longer sees); glued to
    a word it is that word's ("α∗ ⇒")."""
    return start >= 2 and plain[start - 1] in _STARS and not _symbol_char(plain[start - 2])


def _derivation_step(
    plain: str,
    left: int,
    start: int,
    right_start: int,
    derived_end: int,
    *,
    said_before: tuple[int, str] | None = None,
    read_before: int | None = None,
    language: str = "en",
) -> bool:
    """True if the arrow from `start` stands between symbol strings, in a document that names
    a derivation (#845): a word ends at `left` and another starts at `right_start`, neither
    a number, and one of the two words on each side is a symbol, not a prose word ("S ⇒ NP
    VP ⇒ Det N VP", "p(αXγ ⇒ αβγ)"); or a chain of words joins it to the arrow read as a
    derivation step before it, which ended at `derived_end` ("S ⇒ aSb ⇒ aabb"). Between
    prose words ("training ⇒ X", "If it rains ⇒ wet") or beside a number or a bracket ("x >
    0 ⇒ y", "(a) ⇒ b") it is one of logic. The words are those a second run sees: an
    abbreviation read before the arrow is its words (`said_before`, with where they start),
    and the word before them where they are one ("S cf. ∗⇒ NP" is "S compare ∗⇒ NP"), and
    a numeric citation beside it, which the citations step removes, is passed over. A sign
    beside it, which a second run may see as words, is passed over too: one read just before,
    with or without a numeric citation between, whose span starts at `read_before`, and one
    after it. Passing over finds more symbols than a second run, never fewer, so an arrow left
    as printed is left so on a second run ("A ∗⇒[1]⇒A")."""
    if said_before is not None:
        said_start, said = said_before
        before = said.split()[::-1]
        if said_start and plain[said_start - 1] in " \t":
            beyond = _before_citations(plain, said_start - 1, language)
            before += _words_beside(plain, beyond, -1)
        before = before[:_SYMBOL_REACH]
    else:
        end = left if read_before is None else _left_end(plain, read_before)
        end = _before_citations(plain, end, language)
        if ends_marked_symbol(plain, end):
            end -= 1  # "A\u2217 \u2217\u21d2 B" is "A star \u2217\u21d2 B" then
        before = _words_beside(plain, end, -1)
    after = _words_beside(plain, _past_signs(plain, right_start, language), 1)
    if not before or not after:
        return False
    if 0 <= derived_end <= left and _joined_by_words(plain, derived_end, start):
        return True
    return any(map(_symbol, before)) and any(map(_symbol, after))


def _removed_citation(cited: re.Match[str] | None, language: str) -> bool:
    """True if a numeric citation matched is one the citations step removes (#1246)."""
    return cited is not None and not (
        _is_german(language) and ";" in cited["inside"] and _DECIMAL_COMMA.search(cited["inside"])
    )


_NOT_SIGN = re.compile("\u00ac")  # read "not" before a symbol ("A ∗⇒ ¬b", #2703)


def _past_signs(plain: str, position: int, language: str) -> int:
    """Where the words after `position` start past the numeric citations and the signs this
    step may read there (a few, so the step stays linear)."""
    for _ in range(_SYMBOL_REACH + 1):
        position = _past_citations(plain, position, language)
        sign = _SIGN.match(plain, position) or _NOT_SIGN.match(plain, position)
        if sign is None:
            break
        position = _SPACE.match(plain, sign.end()).end()  # type: ignore[union-attr]
    # past the citation after the last of them too ("A ∗⇒=>⇒⇒[1]A", #2859)
    return _past_citations(plain, position, language)


def _past_citations(plain: str, position: int, language: str) -> int:
    """Where the text after `position` goes on past the numeric citations there."""
    while _removed_citation(cited := _NUMERIC_CITATION.match(plain, position), language):
        position = _SPACE.match(plain, cited.end()).end()  # type: ignore[union-attr]
    return position


def _before_citations(plain: str, end: int, language: str) -> int:
    """Where the text before `end` ends without the numeric citations that end there."""
    while end and plain[end - 1] == "]":
        opening = plain.rfind("[", max(0, end - _PROSE_REACH), end)
        cited = _NUMERIC_CITATION.match(plain, opening) if opening >= 0 else None
        if cited is None or cited.end() != end or not _removed_citation(cited, language):
            break
        end = _left_end(plain, opening)
    return end


def _words_beside(plain: str, at: int, step: int) -> list[str]:
    """Up to `_SYMBOL_REACH` words of symbol characters, one space apart, ending at `at`
    (`step` -1) or starting there (`step` 1), the nearest first; none if the nearest is a
    number or there is no word."""
    found: list[str] = []
    while len(found) < _SYMBOL_REACH:
        edge = at
        while (
            0 <= (at - 1 if step < 0 else at) < len(plain)
            and abs(at - edge) < _PROSE_REACH
            and _symbol_char(plain[at - 1 if step < 0 else at])
        ):
            at += step
        word = plain[at:edge] if step < 0 else plain[edge:at]
        if not word or (not found and word[0].isdigit()):
            return found
        found.append(word)
        gap = at - 1 if step < 0 else at
        if not (0 <= gap < len(plain) and plain[gap] in " \t"):
            return found
        at = gap if step < 0 else gap + 1
    return found


def _joined_by_words(plain: str, end: int, start: int) -> bool:
    """True if only words of symbol characters and spaces stand between `end` and `start`."""
    between = plain[end:start]
    return (
        len(between) <= 2 * _PROSE_REACH
        and between.strip(" \t") != ""
        and all(char in " \t" or _symbol_char(char) for char in between)
    )


def _symbol_char(char: str) -> bool:
    return char.isalnum() or char in "_′'\u00ad" or char in ACCENTS


def _symbol(word: str) -> bool:
    """True for a word of a symbol string: letters, perhaps with digits or primes after the
    first, that is no prose word ("S", "NP", "αXγ", "w1"; not "the", "Det", "10")."""
    return not word[0].isdigit() and any(c.isalpha() for c in word) and not _prose_word(word)


def _operand_before_arrow(
    plain: str, left: int, start: int, read_end: int, word_stop: bool
) -> bool:
    """True if an operand ends before the arrow at `start`, on the same line: a word, a
    number, a closing bracket or a sign read as words. An arrow at a line start is a list
    bullet, even if the line before ends in a word; but not after a sign read in English,
    whose reading takes the line break along ("A ⇒\n=> B" is "A implies => B" then)."""
    if left and left == read_end:
        return word_stop is False or _LINE_BREAKS.isdisjoint(plain[left:start])
    if not left or not _LINE_BREAKS.isdisjoint(plain[left:start]):
        return False
    # "A\u2217=>A": the star is read as a word, which a second run sees there
    return bool(_LEFT_OF_ARROW.match(plain, left - 1)) or ends_marked_symbol(plain, left)


def _read_abbreviation_before(
    plain: str, left: int, language: str, abbreviations: tuple[Reading, ...] | None = None
) -> bool:
    """True if an abbreviation the abbreviations step reads with its full stop ends at `left`:
    it is an operand before an arrow or "=", since a second run sees its words there ("Jh.⇒1"
    is "Jahrhundert⇒1" then, #924; "e.g.=1" is "for example=1", #972)."""
    return _abbreviation_before(plain, left, language, abbreviations) is not None


def _abbreviation_before(
    plain: str, left: int, language: str, abbreviations: tuple[Reading, ...] | None = None
) -> tuple[int, str] | None:
    """The words of the abbreviation `_read_abbreviation_before` finds as a second run sees
    them, with where they start, or None. A word glued before the abbreviation is glued to
    its first word then ("AA¨e.g." is "AAfor example" without the accent the clean-up drops,
    #1742)."""
    if left <= 0 or plain[left - 1] != ".":
        return None
    if abbreviations is None:
        abbreviations = readings_of(BEFORE_CITATIONS, plain, language)
    reading = ending_at(abbreviations, left)
    if reading is None:
        return None
    start = reading.start
    while start and reading.start - start < _PROSE_REACH and _symbol_char(plain[start - 1]):
        start -= 1
    return start, plain[start : reading.start] + reading.words


def _named_in_prose(
    plain: str,
    left: int,
    right_start: int,
    *,
    said_before: str | None = None,
    language: str = "en",
    named_end: int = -1,
    joined: bool = False,
) -> bool:
    """True if an ordinary prose word ends at `left` and another starts at `right_start`
    and one of them names the arrow between them ("where ⇒ marks", "The arrow ⇒ denotes",
    "We write ⇒ for"): it is the symbol, not a connective (#867). A symbol is no prose word
    ("A", "x", "α", "αXγ"). `said_before` is the words of an abbreviation read before the
    arrow, whose last word a second run sees there ("z. B. ⇒ Die" is "zum Beispiel ⇒ Die",
    #924). The "Uhr" of a German clock time with minutes is none: the numbers step reads
    "13:30 Uhr" as "13 Uhr 30", so a second run sees the minutes before the arrow (#970).
    An arrow after "and" or "or" right after the arrow named before it, which ended at
    `named_end`, is named with it ("The symbols ⇒ and ⇔ are used."). With `joined` the join
    word at `right_start` goes with a removal after it (`_join_word_goes`), and a second run
    finds the join word after that removal there, a word that names nothing, however either
    is printed ("The arrow ⇒ & [1] and B", #1896)."""
    # a second run sees the word after the citations that go there ("the arrow ⇒ [5] holds"
    # is "the arrow ⇒ holds"), or the noun of a pair the citations step reads ("the arrow ⇒
    # references 1 or 2 holds", #2179)
    right_start = after = _past_removed_citations(plain, right_start, language)
    while after < len(plain) and after - right_start < _PROSE_REACH and _in_word(plain[after]):
        after += 1
    word_after = "" if joined else plain[right_start:after]
    if not joined and _citations_end(plain, right_start, language) is not None:
        word_after = wording_for(language).references
    if not (joined or _prose_word(word_after)):
        return False
    if said_before is not None:
        words = said_before.split()
        word_before = words[-1] if words else ""
    else:
        # the citations that go before the arrow are looked past too ("the arrow [5] ⇒
        # denotes", #2218)
        left = before = _before_removed_citations(plain, left, language)
        while before > 0 and left - before < _PROSE_REACH and _in_word(plain[before - 1]):
            before -= 1
        word_before = plain[before:left]
        if (
            language == "de"
            and word_before == "Uhr"
            and _CLOCK_WITH_MINUTES.search(plain, max(0, before - 16), before)
        ):
            return False
        if (
            0 <= named_end <= before
            and _bare(word_before) in _NAMED_TOO
            and plain[named_end:before].isspace()
        ):
            return True
    if not _prose_word(word_before):
        return False
    german = _is_german(language)
    named_before, named_after = (
        (NAMED_BEFORE_DE, NAMED_AFTER_DE) if german else (_NAMED_BEFORE, _NAMED_AFTER)
    )
    bare_before = _bare(word_before)
    if german and bare_before in ARTICLES_DE and word_after[:1].isupper():
        return True
    return bare_before in named_before or _bare(word_after) in named_after


def _bare(word: str) -> str:
    """A word as the word lists hold it: lowercase, without soft hyphens, which a second run
    no longer sees."""
    return word.replace("\u00ad", "").lower()


# a clock time whose reading ends in its minutes ("13 Uhr 30"); "13:00 Uhr" is "13 Uhr"
_CLOCK_WITH_MINUTES = re.compile(r"\d[:.](?!00)\d\d\s+\Z")


_PROSE_REACH = 40  # a word looked at is at most this long, so long blocks stay linear


def _in_word(char: str) -> bool:
    return char.isalnum() or char == "_" or char == "\u00ad" or char in ACCENTS


def _prose_word(word: str) -> bool:
    """True for an ordinary word: two or more letters (an accent printed apart is part of its
    letter, as the Unicode step joins them), a capital at most first, no Greek letter."""
    letters = [c for c in word if c != "\u00ad" and c not in ACCENTS]
    return (
        0 < len(word) < _PROSE_REACH
        and len(letters) >= 2
        and all(c.isalpha() and not _greek(c) for c in letters)
        and all(c.islower() for c in letters[1:])
    )


def _greek(char: str) -> bool:
    return "\u0370" <= char <= "\u03ff" or "\u1f00" <= char <= "\u1fff"


def _operand_after_arrow(plain: str, position: int, language: str, derivation: bool) -> bool:
    """True if an operand follows the arrow whose right side starts at `position` as a
    second run sees it: past its negation signs ("⇒ ¬B", "⇒ ¬ ¬B"), a negation sign counting
    only with an operand after it ("A ⇒ ¬.", #853), and past the citations beside them,
    which the citations step removes ("A ⇒ ¬[1]." is "A ⇒ ¬.", "A ⇒ ¬[1]B" is "A ⇒ ¬B",
    #1246), negated or not, author-year, paged or in a list ("A ⇒ (Smith, 2019)." is "A
    ⇒.", "A ⇒ ¬[1] and [2]." "A ⇒ ¬.", #1302), but for a numeric pair joined by "or" or
    "bzw.", which that step reads ("A ⇒ [1] or [2]." is "A ⇒ references 1 or 2."). A word
    after a spaced negation sign is no operand either: the sign negates nothing ("A ⇒ ¬ and
    B", #1302), while a symbol, a single letter or a word glued to it is negated ("A ⇒ ¬ B",
    "A ⇒ ¬and"). An arrow after a removed citation is one: a second run sees its words; so
    is a join word that goes with a bracket after it right after the arrow then ("A ⇒ [1] &
    [B]" is "A ⇒ & [B]", #1896)."""
    at, negated, cited, cited_end = position, False, False, position
    while True:
        if negation := _NEGATIONS.match(plain, at):
            at, negated = negation.end(), True
            continue
        run = _citations_end(plain, at, language)
        if run is None:
            break
        end, read = run
        if read:
            return True  # a pair the citations step reads: "references 1 or 2" (#622, #2059)
        cited = True
        at, cited_end = _SPACE.match(plain, end).end(), end  # type: ignore[union-attr]
    if negated and at and plain[at - 1].isspace():
        word = _WORD_AFTER.match(plain, at)
        if word is not None and _prose_word(word.group()):
            return False
    if _OPERAND.match(plain, at):
        return True
    if not cited:
        return False
    if not negated:
        seen = plain[:position] + plain[cited_end:]
        if _join_word_goes(seen, _left_end(seen, position), None, language):
            return True
    ahead = _STARRED_ARROW_AHEAD if derivation else _ARROW_AHEAD
    return ahead.match(plain, at) is not None


def _operand_after_sign(plain: str, at: int, language: str) -> bool:
    """True if an operand starts at `at`, after a comparison sign, as a second run sees it:
    past the author-year citations there, which the citations step removes, one or a run of
    them ("x ≤ (Smith, 2019) 3" is "x ≤ 3", but "x ≤ (Smith, 2019) / Table" is "x ≤ /
    Table" and "x ≤ (Smith, 2019)." "x ≤.", #2183). A numeric bracket right after the sign
    is no citation to that step and stays, an operand ("x ≤ [1] / Table"). Past a removed
    citation a slash before a symbol or a number counts with it, as the slashes step keeps
    that slash after the sign's words on a second run ("x ≥ (Smith, 2019) / y"), while one
    before a word, citations it removes aside, would read "and" there ("x ≤ (Smith, 2019) /
    (Lee, 2018) Table" is "x ≤ / Table")."""
    end = _citation_end(plain, at, language)
    if (
        end is None
        or _NUMERIC_CITATION.match(plain, at)
        or _citation_shapes(_language_of(language))[0].match(plain, at)
    ):
        return _operand_at(plain, at, language)
    at = _past_removed_citations(plain, at, language)
    if plain[at : at + 1] == "/":
        return _operand_after_slash(plain, at, language)
    return _operand_at(plain, at, language)


def _operand_after_slash(plain: str, at: int, language: str) -> bool:
    after = _SPACE.match(plain, at + 1).end()  # type: ignore[union-attr]
    after = _past_removed_citations(plain, after, language)
    return _operand_at(plain, after, language) and not _WORD_START.match(plain, after)


def _operand_at(plain: str, at: int, language: str) -> bool:
    """True if an operand starts at `at`; in German a decimal printed without its zero is one
    ("p < ,05", #2656)."""
    return bool(
        _OPERAND.match(plain, at) or (_is_german(language) and _COMMA_START.match(plain, at))
    )


def _citations_end(plain: str, at: int, language: str) -> tuple[int, bool] | None:
    """Where the citations beside an arrow that start at `at` end, one or a list of them
    (`_citation_shapes`), and whether the citations step reads them rather than removing
    them, as it reads a numeric pair joined by "or" or "bzw." ("references 1 or 2", #622,
    #2059); None if no citation starts there."""
    end = _citation_end(plain, at, language)
    if end is None:
        return None
    gap = _citation_shapes(_language_of(language))[1]
    read_joins = CITATION_WORDS[_language_of(language)].before
    items, numeric, either = 1, plain[at] == "[", False
    while (joined := gap.match(plain, end)) and (
        more := _citation_end(plain, joined.end(), language)
    ) is not None:
        numeric = numeric and plain[joined.end()] == "["
        either = either or (joined["or"] or "").lower() in read_joins
        end, items = more, items + 1
    return end, items == 2 and numeric and either


def _past_removed_citations(plain: str, at: int, language: str) -> int:
    """Where the text after `at` goes on as a second run sees it: past the citations there
    that the citations step removes, but not past a pair it reads."""
    while (run := _citations_end(plain, at, language)) is not None and not run[1]:
        at = _SPACE.match(plain, run[0]).end()  # type: ignore[union-attr]
    return at


def _before_removed_citations(plain: str, end: int, language: str) -> int:
    """Where the text before `end` ends as a second run sees it: before the citations there
    that the citations step removes, or `end` itself where that step reads them, as a pair
    joined by "or" or after a word that may need its citation ("denoted by [5] ⇒", "They
    use [5] ⇒")."""
    at = start = end
    while at and plain[at - 1] in ")]":
        opener = "(" if plain[at - 1] == ")" else "["
        opening = plain.rfind(opener, max(0, at - _LOOK_CITATION), at)
        if opening < 0 or _citation_end(plain, opening, language) != at:
            break
        start, at = opening, _left_end(plain, opening)
        # a list: on to the citation before the comma or the join word between them
        reach = max(0, at - _PROSE_REACH)
        previous = max(plain.rfind(")", reach, start), plain.rfind("]", reach, start))
        gap = _citation_shapes(_language_of(language))[1]
        if previous >= 0 and gap.fullmatch(plain, previous + 1, start):
            at = previous + 1
    if start == end or _past_removed_citations(plain, start, language) < end:
        return end
    word = plain[max(0, at - _PROSE_REACH) : at].split()[-1:]
    words = CITATION_WORDS[_language_of(language)]
    needed = words.before | words.verbs | words.bare_verbs | words.participles
    return end if word and word[0].lower() in needed else _left_end(plain, start)


@cache
def _citation_shapes(language: str) -> tuple[re.Pattern[str], re.Pattern[str]]:
    """What this step looks past beside an arrow besides a numeric citation and an
    author-year one, in `language` ("en" or "de"): a numeric citation with its source's page
    ("[12, p. 3]", "[1, S. 3]", #257) and what joins two citations of a list ("[1] and [2]",
    "[1], [2]", "[1] & [2]", "[1] sowie [2]", "[1], [2] or [3]", #257, #1401, #1396, #622),
    as the citations step's own words say them; the group "or" holds a word that joins as
    "or" does ("or", "bzw.", #2059)."""
    words = CITATION_WORDS[language]
    page = r"[1-9]\d{0,4}"
    paged = re.compile(
        rf"\[\s*{CITATION_NUMBER}\s*,\s*(?:{words.page_lead})\s*{page}"
        rf"(?:\s*[-–—]\s*{page})?\s*\](?![.,]?\d)"
    )
    joins = "|".join(map(re.escape, (words.and_word, *words.run_words)))
    ors = "|".join(map(re.escape, (words.or_word, *(word for word, _ in words.or_words))))
    # a join word first, so that ", or [2]" is a join by "or" and not a comma before a word
    gap = re.compile(rf"(?:\s*,)?\s+(?:(?P<or>{ors})|{joins})\s+|(?:\s*,)?\s*&\s*|\s*[,;]\s*")
    return paged, gap


def _citation_end(plain: str, at: int, language: str) -> int | None:
    """Where a bracket at `at` ends that the citations step removes as a citation beside an
    arrow (`_operand_after_arrow`), or None: a numeric one, unless a number is glued after it
    ("[1; 3],1") or it holds a German interval of decimals (#1246), one with its source's
    page, or one whose every ";"-part is an author-year citation, round or square, as that
    step judges a part on its own ("(Smith, 2019)", "[Smith et al. 2019]", #1302)."""
    if cited := _NUMERIC_CITATION.match(plain, at):
        inside = cited["inside"]
        if _is_german(language) and ";" in inside and _DECIMAL_COMMA.search(inside):
            return None
        return cited.end()
    paged, _ = _citation_shapes(_language_of(language))
    if cited := paged.match(plain, at):
        return cited.end()
    opening = plain[at : at + 1]
    if opening not in _BRACKETS:
        return None
    end = plain.find(")" if opening == "(" else "]", at + 1, at + _LOOK_CITATION)
    inside = plain[at + 1 : end]
    if end < 0 or not inside.strip() or any(c in inside for c in "()[]"):
        return None
    if author_year_bracket(inside, _language_of(language)):
        return end + 1
    return None


def _left_end(plain: str, start: int) -> int:
    """Where the text before `start` ends without its trailing white space (no copy, so the
    step stays linear on long blocks)."""
    while start and plain[start - 1].isspace():
        start -= 1
    return start


def _arrow_after(plain: str, end: int, line_ends: bool) -> bool:
    """True if a "-" or "−" right after the sign makes an arrow, not a negative number."""
    if end >= len(plain) or plain[end] not in "-−":
        return False
    return not (_starts_number(plain, end + 1) or _number_past_line_end(plain, end, line_ends))


def _number_past_line_end(plain: str, at: int, line_ends: bool) -> bool:
    """With `line_ends`, True if the "-" at `at` ends a line and the line-end hyphens step
    keeps it with the number starting the next, which a second run sees glued to it ("<-\n3"
    is "<-3", #2153)."""
    return (
        line_ends
        and plain[at : at + 2] == "-\n"
        and kept_next_to_a_digit_or_mark(plain, at, at + 1)
        and _starts_number(plain, at + 2)
    )


def _starts_number(plain: str, at: int) -> bool:
    return bool(_NUMBER_START.match(plain, at))
