# ruff: noqa: RUF001
# (minus signs, dashes and Greek letters are what these rules are about)
"""Statistics read as words (TP-11, #67): unit cases and properties of `StatisticsStep`."""

import ast
import re
import unicodedata
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from hypothesis import example, given
from linear_time import assert_linear
from notation_texts import notation_documents

from sci2audio.core import Block, BlockKind, Document, EditKind, Span, apply_edits
from sci2audio.testing import check_text_step, make_document
from sci2audio.textprep import (
    Category,
    StatisticsStep,
    StepContext,
    notation,
    run_steps,
    spoken_text,
    statistics,
    units,
)
from sci2audio.textprep.citations import WORDS as CITATION_WORDS
from sci2audio.textprep.readings import readings_of
from sci2audio.textprep.statistics import MAX_JOINED_INTERVALS

EN = StepContext("en")
STEP = StatisticsStep()


def read(text: str, kind: BlockKind = BlockKind.PARAGRAPH) -> str:
    document = make_document([(kind, text)])
    return spoken_text(apply_edits(document, STEP.find(document, EN)))


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # S1 operators, spaced or not, before a number, a letter or a bracket
        ("n = 35", "n equals 35"),
        ("p<.05", "p less than .05"),
        ("p < .001", "p less than .001"),
        ("x > 3", "x greater than 3"),
        ("n>30", "n greater than 30"),
        ("0 ≤ i ≤ N", "0 less than or equal to i less than or equal to N"),
        ("a ⩽ b, c ≦ d", "a less than or equal to b, c less than or equal to d"),
        ("aged ≥ 18", "aged greater than or equal to 18"),
        ("a ⩾ b ≧ c", "a greater than or equal to b greater than or equal to c"),
        ("x ≠ 2", "x not equal to 2"),
        ("Y, Z \u0338= S", "Y, Z not equal to S"),
        ("Y =\u0338 S", "Y not equal to S"),
        ("(± 12%)", "(plus or minus 12%)"),
        ("4.2 ± 1.1", "4.2 plus or minus 1.1"),
        ("±SD", "plus or minus SD"),
        ("a ∓ b", "a minus or plus b"),
        ("τ ≪ 1 and ωτ ≫ 1", "τ much less than 1 and ωτ much greater than 1"),
        ("for < 5% of", "for less than 5% of"),
        ("G = (N, Σ)", "G equals (N, Σ)"),
        ("r = −.32", "r equals −.32"),  # the minus sign is the numbers step's
        ("x≥-3", "x greater than or equal to -3"),
        ("w =\nw1", "w equals w1"),
        ("∆ = 0.883 and ∇ = 0", "∆ equals 0.883 and nabla equals 0"),  # #132
        ("W = ⟨A, B⟩ and ⟨x⟩ = 1", "W equals ⟨A, B⟩ and ⟨x⟩ equals 1"),
        # S2 degrees of freedom
        ("t(34) = 2.45", "t of 34 equals 2.45"),
        ("F(2, 57) = 4.31", "F of 2 and 57 equals 4.31"),
        ("t(33.4) < 1", "t of 33.4 less than 1"),
        ("r(48) = .32", "r of 48 equals .32"),
        ("H(2) = 7.1, U(1)=3", "H of 2 equals 7.1, U of 1 equals 3"),
        # S3 squared statistics
        ("R2 = .45", "R squared equals .45"),
        ("R² = .45 and r² < .1", "R squared equals .45 and r squared less than .1"),
        ("η2 = .06, ηp2 = .1", "eta squared equals .06, partial eta squared equals .1"),
        (
            "η²p = .1 and ηp² = .2",
            "partial eta squared equals .1 and partial eta squared equals .2",
        ),
        ("ω² = .03, ε2 = .02", "omega squared equals .03, epsilon squared equals .02"),
        ("χ2(1) = 5.6", "chi-square of 1 equals 5.6"),
        ("χ²(2, N = 1,200) = 9.1", "chi-square of 2, N equals 1,200 equals 9.1"),
        # S4 confidence intervals
        ("95% CI [1.2, 3.4]", "95% confidence interval 1.2 to 3.4"),
        ("95 % CI (−0.5; 1.1)", "95 % confidence interval −0.5 to 1.1"),
        ("CI = [1.2, 3.4]", "confidence interval equals 1.2 to 3.4"),
        ("95% CIs overlap", "95% confidence intervals overlap"),
        ("CI: 1.2–3.4", "confidence interval: 1.2–3.4"),  # the range is the numbers step's
        ("95%CI[1.2,3.4]", "95% confidence interval 1.2 to 3.4"),  # glued (#132)
        ("(95%CI[1.2,3.4])", "(95% confidence interval 1.2 to 3.4)"),
        ("95% CI [1, 3]of all", "95% confidence interval 1 to 3 of all"),
        # S5 odds ratio
        ("OR = 1.5", "odds ratio equals 1.5"),
        # not test statistics or squared names: only the operator is read
        ("Wait(3) = 2 and f(2) = 1", "Wait(3) equals 2 and f(2) equals 1"),
        ("Rp2 = 3", "Rp2 equals 3"),  # only eta has a partial form
        ("(OR < 2)", "(odds ratio less than 2)"),
        # math-italic letters are found too
        ("\U0001d45d < .05", "\U0001d45d less than .05"),
        ("\U0001d702\U0001d45d2 = .1", "partial eta squared equals .1"),
    ],
)
def test_statistics_read_as_words(printed: str, said: str) -> None:
    assert read(printed) == said


@pytest.mark.parametrize(
    "printed",
    [
        # "=>" between two operands is read "implies" since #796; "==>" is no arrow of it;
        # "<=", "!=" and "==" are read since #3032
        "X -> Y and a <- b and a ==> b and a >>= b and a<==b",
        "n!=120 and a==b and ==marked==",
        "<i>x</i> and <sup>2</sup>",
        "a<b",  # no space, a letter after: not read as a comparison
        "= 5",  # nothing before "="
        "x =",  # nothing after
        "R2 values and the CI of each",  # no operator, no percentage, no bracket
        "the OR operator",
        "SD and M and HR and df",  # left for the voice to spell
        "η2 alone",
        "",
    ],
)
def test_what_is_not_statistics_is_left_alone(printed: str) -> None:
    assert read(printed) == spoken_text_of(printed)


def spoken_text_of(text: str) -> str:
    return " ".join(text.split())


def test_each_edit_quotes_the_printed_notation() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "So t(34) = 2.45 (95% CI [1, 3])")])
    edits = STEP.find(document, EN)
    about = 'confidence interval "[1, 3]" read as "1 to 3"'
    assert [(e.span, e.kind, e.replacement, e.reason) for e in edits] == [
        (Span(0, 4, 8), EditKind.REPLACE, " of 34", 'degrees of freedom "(34)" read as "of 34"'),
        (Span(0, 8, 11), EditKind.REPLACE, " equals ", '"=" read as "equals"'),
        (Span(0, 21, 23), EditKind.REPLACE, "confidence interval",
         '"CI" read as "confidence interval"'),
        (Span(0, 24, 25), EditKind.REMOVE, "", f"{about}: bracket not read"),
        (Span(0, 26, 28), EditKind.REPLACE, " to ", f'{about}: "," read as "to"'),
        (Span(0, 29, 30), EditKind.REMOVE, "", f"{about}: bracket not read"),
    ]  # fmt: skip
    assert {e.step for e in edits} == {"statistics"}


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("00\u00d7=0", "00 times equals 0"),  # the units step reads the times sign
        ("x \u2248 = 1", "x approximately equals 1"),
        ("00\u00b1\u00b8C", "00 plus or minus \u00c7"),  # the Unicode step joins the accent
    ],
)
def test_signs_and_accents_other_steps_read_are_read_on_the_first_run(
    printed: str, said: str
) -> None:
    """Else a second run on the script reads the operator (#132)."""
    document = make_document([(BlockKind.PARAGRAPH, printed)])
    run = run_steps(document, EN, strict=True)
    assert spoken_text(run.script()) == said
    again = make_document([(BlockKind.PARAGRAPH, "".join(p.text for p in run.script()))])
    assert spoken_text(run_steps(again, EN, strict=True).script()) == said


@pytest.mark.parametrize(
    "kind", [BlockKind.FURNITURE, BlockKind.TABLE, BlockKind.FORMULA, BlockKind.FIGURE]
)
def test_blocks_other_steps_claim_whole_are_not_read(kind: BlockKind) -> None:
    document = make_document([Block(kind, "p < .05")])
    assert STEP.find(document, EN) == []


@pytest.mark.parametrize("kind", [BlockKind.HEADING, BlockKind.CAPTION, BlockKind.FOOTNOTE,
                                  BlockKind.LIST_ITEM])  # fmt: skip
def test_every_other_block_kind_is_read(kind: BlockKind) -> None:
    assert read("p < .05", kind) == "p less than .05"


def test_english_and_german() -> None:
    """German has its own rules since #130 (test_textprep_numbers_statistics_de.py)."""
    assert STEP.handles("en-GB")
    assert STEP.handles("de")
    assert not STEP.handles("fr")


@pytest.mark.timeout(60)
@pytest.mark.parametrize(
    ("sized", "size"),
    [
        (
            lambda n: "t(34) = 2.45, p = .021, F(2, 57) = 4.31, p < .001, 95% CI [1.2, 3.4]. " * n,
            1400,
        ),
        (lambda n: "0 ≤ i ≤ k ≤ N and w = w1 · · · wN with G = (N, Σ, S, R, p). " * n, 1700),
        (lambda n: "a = " * n, 25_000),
        (lambda n: "95% CI [" * n, 12_000),
        (lambda n: "<i>" * n, 30_000),
        (lambda n: "x" + " " * n + "= 3", 100_000),
        (lambda n: "A ⇒ =⇒ <=> " * n, 9_000),  # #796
        (lambda n: "x" + " " * n + "⇒ y", 100_000),  # far from its operand
    ],
    ids=[
        "results",
        "maths",
        "equals-chain",
        "ci-chain",
        "tags",
        "long-space",
        "arrows",
        "arrow-far",
    ],
)
def test_long_and_pathological_blocks_take_linear_time(
    sized: Callable[[int], str], size: int
) -> None:
    """About 100,000 characters each: no look back over the whole block (#132)."""
    assert_linear(
        lambda text: STEP.find(make_document([(BlockKind.PARAGRAPH, text)]), EN), sized, size
    )


# ---- properties ------------------------------------------------------------------------------


@given(notation_documents())
@example(make_document([(BlockKind.PARAGRAPH, "A⇒\u00a8 where⇒Det")]))  # #2860
@example(make_document([(BlockKind.PARAGRAPH, "3–3\x1bA\u00af÷0")]))  # #2860
def test_the_step_keeps_the_contract_on_any_document(document: Document) -> None:
    check_text_step(STEP, [document], allow_ask=False)


def digits(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", text) if c.isdigit())


@example(make_document([(BlockKind.PARAGRAPH, "\u00db\u00b2")]))  # "U-hat squared" (#2814)
@given(notation_documents())
def test_the_step_keeps_every_number_and_drops_only_the_2_of_a_squared_name(
    document: Document,
) -> None:
    for edit in STEP.find(document, StepContext(document.language)):
        printed = document.text_of(edit.span)
        if re.search(r'read as "(?:partial )?[\w-]+ squared"|read as "chi-square"', edit.reason):
            assert digits(printed) == "2"
            assert digits(edit.replacement) == ""
        else:
            assert digits(printed) == digits(edit.replacement), edit


@pytest.mark.parametrize(
    ("printed", "said"),
    [  # #151: a bracketed pair joined on after an interval is an interval too
        ("two CIs [1, 3] and [2, 4].", "two confidence intervals 1 to 3 and 2 to 4."),
        ("CIs [1, 3], [2, 4] and [5, 6].", "confidence intervals 1 to 3, 2 to 4 and 5 to 6."),
        ("95% CI [1, 3] or [2, 4].", "95% confidence interval 1 to 3 or 2 to 4."),
        ("the CI: [1, 3].", "the confidence interval: 1 to 3."),
        # a bracket after other words is not joined on
        (
            "95% CI [1, 3] and the [2, 4] range.",
            "95% confidence interval 1 to 3 and the [2, 4] range.",
        ),
    ],
)
def test_intervals_joined_on_after_a_ci_are_read(printed: str, said: str) -> None:
    assert read(printed) == said


def test_confidence_intervals_read_the_same_on_a_second_run() -> None:
    """#151: with the citations step, the joined bracket must not turn into references on a
    second run of the whole chain."""
    document = make_document([(BlockKind.PARAGRAPH, "The two CIs [1, 3] and [2, 4] overlap.")])
    first = spoken_text(run_steps(document, EN, strict=True).script())
    again = make_document([(BlockKind.PARAGRAPH, first)])
    assert first == "The two confidence intervals 1 to 3 and 2 to 4 overlap."
    assert spoken_text(run_steps(again, EN, strict=True).script()) == first


@pytest.mark.parametrize(
    ("printed", "said"),
    [  # #208: a bracket joined on that is no pair is a citation, as on main
        (
            "The 95% CI [1, 3] and [12] agree.",
            "The 95% confidence interval 1 to 3 and reference 12 agree.",
        ),
        (
            "The effect (95% CI [1, 3], [12]) holds.",
            # the "," goes with the citation (#272, D-577)
            "The effect (95% confidence interval 1 to 3) holds.",
        ),
        (
            "Noise CI [1, 3] and [2-6, 16] here.",
            "Noise confidence interval 1 to 3 and references 2 to 6 and 16 here.",
        ),
        ("CI [a, b] and [12] hold.", "confidence interval [a, b] and reference 12 hold."),
        # the steps agree on the last interval; the bracket after it cites
        (
            "The CIs "
            + ", ".join(f"[{n}, {n + 1}]" for n in range(1, MAX_JOINED_INTERVALS + 2))
            + " hold.",
            "The confidence intervals "
            + ", ".join(f"{n} to {n + 1}" for n in range(1, MAX_JOINED_INTERVALS + 1))
            + ", hold.",
        ),
    ],
)
def test_after_the_intervals_a_citation_reads_the_same_on_both_runs(
    printed: str, said: str
) -> None:
    document = make_document([(BlockKind.PARAGRAPH, printed)])
    first = spoken_text(run_steps(document, EN, strict=True).script())
    again = make_document([(BlockKind.PARAGRAPH, first)])
    assert first == said
    assert spoken_text(run_steps(again, EN, strict=True).script()) == first


def test_the_citations_step_leaves_alone_exactly_the_intervals_read_here() -> None:
    text = "CIs " + ", ".join(f"[{n}, {n + 1}]" for n in range(12)) + " and [3]."
    # the readings that start at a square bracket: the intervals' openings, left out
    openings = {r.start for r in readings_of("statistics", text, "en") if text[r.start] == "["}
    assert len(openings) == MAX_JOINED_INTERVALS
    assert sorted(openings) == [m.start() for m in re.finditer(r"\[", text)][:MAX_JOINED_INTERVALS]


@pytest.mark.parametrize(
    "printed",
    [  # #208: the citations step finds the intervals in the text as read
        "two CIs [1, 3] and \u200b[2, 4] overlap.",
        "two CIs [1, 3]\u200b and [2, 4] overlap.",
        "two C\u00adIs [1, 3] and [2, 4] overlap.",
        "two \U0001d436\U0001d43cs [1, 3] and [2, 4] overlap.",
    ],
)
def test_intervals_behind_unread_characters_and_math_letters_are_no_citations(
    printed: str,
) -> None:
    document = make_document([(BlockKind.PARAGRAPH, printed)])
    first = spoken_text(run_steps(document, EN, strict=True).script())
    again = make_document([(BlockKind.PARAGRAPH, first)])
    assert first == "two confidence intervals 1 to 3 and 2 to 4 overlap."
    assert spoken_text(run_steps(again, EN, strict=True).script()) == first


def test_a_minus_after_a_sign_is_a_negative_number_not_an_arrow() -> None:
    """ "<-2" compares with minus two; "<- b" is an arrow (mutation run, #80)."""
    assert read("x <-2 y") == "x less than -2 y"
    assert read("x <- y") == "x <- y"


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # the citations step removes a numeric citation after a negation sign, so it is no
        # operand: a second run sees "A ⇒ ¬." (#1246)
        ("So A ⇒ ¬[1].", "So A ⇒ ¬[1]."),
        ("So A ⇒ ¬ [1, 2].", "So A ⇒ ¬ [1, 2]."),
        ("So A ⇒ ¬[3–5a].", "So A ⇒ ¬[3–5a]."),
        ("So A ⇒ ¬[1][2]", "So A ⇒ ¬[1][2]"),
        # ... and what follows it is the operand, as a second run sees it
        ("So A ⇒ ¬[1]B.", "So A implies not [1]B."),
        # ... and a bracket the citations step keeps is an operand: a number glued after it,
        # a letter that is no suffix of a number (#1246)
        ("So A ⇒ ¬[1; 3],1.", "So A implies ¬[1; 3],1."),
        ("So A ⇒ ¬[1a-2].", "So A implies ¬[1a-2]."),
        ("So A ⇒¬¬[12; 14].", "So A ⇒¬¬[12; 14]."),
        # ... while a bracket of a letter or a zero is an operand, as before
        ("So A ⇒ ¬[B].", "So A implies ¬[B]."),
        ("So A ⇒ ¬[0, 1].", "So A implies ¬[0, 1]."),
    ],
)
def test_a_citation_after_a_negation_sign_is_no_operand(printed: str, said: str) -> None:
    assert read(printed) == said


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # a citation the citations step removes is no operand, negated or not: a second run
        # sees "A ⇒ ¬." or "A ⇒." (#1302)
        ("So A ⇒ ¬(Smith, 2019).", "So A ⇒ ¬(Smith, 2019)."),
        ("So A ⇒ ¬[12, p. 3].", "So A ⇒ ¬[12, p. 3]."),
        ("So A ⇒ ¬[1] and [2].", "So A ⇒ ¬[1] and [2]."),
        ("So A ⇒ [1].", "So A ⇒ [1]."),
        ("So A ⇒ (Smith, 2019).", "So A ⇒ (Smith, 2019)."),
        ("So A ⇒ [Smith et al. 2019].", "So A ⇒ [Smith et al. 2019]."),
        ("So A ⇒ [1], [2] and [3].", "So A ⇒ [1], [2] and [3]."),
        ("So A ⇒ [1], [2] or [3].", "So A ⇒ [1], [2] or [3]."),
        ("So A ⇒ (Smith, 2019) or (Lee, 2020).", "So A ⇒ (Smith, 2019) or (Lee, 2020)."),
        ("So A ⇒ (Smith, 2019; Lee, 2020).", "So A ⇒ (Smith, 2019; Lee, 2020)."),
        # ... a spaced negation sign before a word negates nothing (#1302)
        ("So A ⇒ ¬ and B", "So A ⇒ ¬ and B"),
        ("So A ⇒ ¬[1] and B", "So A ⇒ ¬[1] and B"),
        # ... while what follows a citation is the operand, and so is a letter after a spaced
        # negation sign, a word glued to it, a bracket that is no citation, a mixed bracket
        # and an arrow after the citation, which a second run sees as the words it reads
        ("So A ⇒ (Smith, 2019) B here.", "So A implies (Smith, 2019) B here."),
        ("So A ⇒ [1] and B", "So A implies [1] and B"),
        # ... a numeric pair joined by "or", which the citations step reads ("references 1
        # or 2", #622)
        ("So A ⇒ [1] or [2].", "So A implies [1] or [2]."),
        ("So A ⇒ [1], or [2].", "So A implies [1], or [2]."),
        # ... and a join word that goes with a bracket after it, which a second run sees
        # right after the arrow (#1896)
        ("So A ⇒ [1] & [B] here.", "So A implies [1] & [B] here."),
        ("So A ⇒ ¬[1] or [2].", "So A implies ¬[1] or [2]."),
        ("So A ⇒ ¬ B.", "So A implies ¬ B."),
        ("So A ⇒ ¬and B", "So A implies ¬and B"),
        ("So A ⇒ (B ∨ C).", "So A implies (B or C)."),
        ("So A ⇒ (RNNGs; Dyer et al., 2016).", "So A implies (RNNGs; Dyer et al., 2016)."),
        ("So A ⇒ [1] ⇒ B.", "So A implies [1] implies B."),
        ("So A ⇒ ¬[1] ⇒ B.", "So A implies ¬[1] implies B."),
    ],
)
def test_an_arrow_before_only_a_citation_or_a_spaced_negation_and_a_word_is_not_read(
    printed: str, said: str
) -> None:
    assert read(printed) == said


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("Also A ⇒ [1].", "Also A ⇒ [1]."),
        ("Also A ⇒ ¬[1, S. 3].", "Also A ⇒ ¬[1, S. 3]."),
        ("Also A ⇒ ¬(Müller 2019).", "Also A ⇒ ¬(Müller 2019)."),
        ("Also A ⇒ ¬[1] und [2].", "Also A ⇒ ¬[1] und [2]."),
        ("Also A ⇒ [1] sowie [2].", "Also A ⇒ [1] sowie [2]."),
        ("Also A ⇒ [1] bzw. [2].", "Also A daraus folgt [1] bzw. [2]."),
        # the citations step reads a pair joined by any form of "bzw." (#2147)
        ("Also A ⇒ [1] beziehungsweise [2].", "Also A daraus folgt [1] beziehungsweise [2]."),
        ("Also A ⇒ [1] bzw [2].", "Also A daraus folgt [1] bzw [2]."),
        ("Also A ⇒ ¬ und B", "Also A ⇒ ¬ und B"),
        ("Also A ⇒ ¬B.", "Also A daraus folgt nicht B."),
    ],
)
def test_a_german_arrow_before_only_a_citation_is_not_read(printed: str, said: str) -> None:
    assert read_de(printed) == said


def test_the_arrow_set_has_one_copy_the_steps_share() -> None:
    """#1013: the statistics and units steps leave the same signs beside an arrow as printed,
    so both use `notation.ARROW_JOINS`; no text step holds a copy of it (#1249)."""
    assert statistics.ARROW_JOINS is notation.ARROW_JOINS
    assert units.ARROW_JOINS is notation.ARROW_JOINS
    copies = sorted(
        {
            f"{path.name}:{line}"
            for path in sorted(Path(notation.__file__).parent.glob("*.py"))
            for line, literal in _literals(ast.parse(path.read_text(encoding="utf-8")))
            if _holds_the_arrow_set(literal)
        }
    )
    found = [copy for copy in copies if not copy.startswith("notation.py:")]
    assert found == [], f"share notation.ARROW_JOINS instead of a copy: {found}"
    assert len(copies) == 1, f"the set itself is found once, in notation.py: {copies}"


def _literals(tree: ast.AST) -> Iterator[tuple[int, str]]:
    """Each string a module spells, with its line: a string constant, the strings of a set,
    tuple or list together ({"<", ">", ...}) and those joined by "|" together
    (frozenset("<>") | frozenset("=-"))."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.lineno, node.value
        elif isinstance(node, (ast.Set, ast.Tuple, ast.List)) or (
            isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr)
        ):
            strings = [
                inner.value
                for inner in ast.walk(node)
                if isinstance(inner, ast.Constant) and isinstance(inner.value, str)
            ]
            yield node.lineno, "".join(strings)


_ESCAPE = re.compile(r"\\(?:u([0-9a-fA-F]{4})|U([0-9a-fA-F]{8})|x([0-9a-fA-F]{2}))")


def _signs(literal: str) -> set[str]:
    """The signs a literal spells, as a regular expression's character class means them: the
    escapes of a raw string decoded ("\\u2212" is the minus sign, "\\-" is "-"), its classes ("\\s")
    and brackets left out."""
    decoded = _ESCAPE.sub(lambda m: chr(int(m[1] or m[2] or m[3], 16)), literal)
    decoded = re.sub(r"\\[A-Za-z]", "", decoded).replace("\\", "")
    return set(decoded) - set("[]^")


def _holds_the_arrow_set(literal: str) -> bool:
    """True for a literal most of whose signs are the arrow set's, holding most of them: a
    copy, maybe reordered, split in two, one sign off, or a character class of it."""
    signs = _signs(literal)
    shared = signs & notation.ARROW_JOINS
    return len(shared) >= len(notation.ARROW_JOINS) - 2 and len(shared) >= 0.75 * len(signs)


def test_the_copy_check_finds_a_copy() -> None:
    assert _holds_the_arrow_set("<>=-−!:~|⇐")
    assert _holds_the_arrow_set("⇐|~:!−-=><")  # reordered
    assert _holds_the_arrow_set("<>=-!:~|")  # one sign off
    assert _holds_the_arrow_set(r"[<>=\-\u2212!:~|\u21d0]")  # a raw character class
    assert _holds_the_arrow_set("[<>=\\-\u2212!:~|\u21d0\\s]")
    assert not _holds_the_arrow_set("<>=")
    assert not _holds_the_arrow_set(r"(?:<=>|=>)(?![<>=])")


# ---- what the 1.5.0 mutation run showed untested (#1125) -------------------------------------

DE = StepContext("de")


def read_de(text: str) -> str:
    document = make_document([(BlockKind.PARAGRAPH, text)])
    return spoken_text(apply_edits(document, STEP.find(document, DE)))


@pytest.mark.parametrize(
    ("printed", "language"),
    [
        ("n = 35, p < .05, t(34) = 2, F(2, 57) = 4.31", "en"),
        ("p < .05 (95% CI [1.2, 3.4]), OR = 1.5, R2 = .45", "en"),
        ("χ²(2, N = 1,200) = 9.1 and A ⇒ B", "en"),
        ("x = 3 und y ≤ 4, A ⇒ B", "de"),
    ],
)
def test_the_readings_are_the_step_edits(printed: str, language: str) -> None:
    """Other steps learn of this step's readings (#1107), so they must be its edits. Asked
    of `find_readings` itself: `readings_of` caches its answers by text (#1125)."""
    document = make_document([(BlockKind.PARAGRAPH, printed)])
    edits = STEP.find(document, StepContext(language))
    readings = statistics.find_readings(printed, language)
    assert edits
    assert [(r.start, r.end, r.words) for r in readings] == [
        (e.span.start, e.span.end, e.replacement) for e in edits
    ]
    assert {r.category for r in readings} == {StatisticsStep.category}


def test_a_german_tag_with_more_subtags_reads_german() -> None:
    """ "de-CH-1901" is German as "de" is: only the first subtag names the language."""
    text = "p < .05 und A ⇒ B"
    assert statistics.find_readings(text, "de-CH-1901") == statistics.find_readings(text, "de")
    assert read(text) != read_de(text)


@pytest.mark.parametrize(
    ("printed", "language", "said"),
    [
        ("Es gilt x <siehe https://x.org/a 3 hier.", "de", "kleiner als"),
        ("Es gilt x <https://x.org/a 3 hier.", "de", "kleiner als"),
        ("It holds x <see https://x.org/a 3 here.", "en", "less than"),
        ("It holds x >https://x.org/a 3 here.", "en", "greater than"),
        ("It holds x <see https://x.org/a y here.", "en", "less than"),  # "x < y"
    ],
)
def test_a_comparison_sign_glued_to_a_removed_link_is_judged_past_it(
    printed: str, language: str, said: str
) -> None:
    # the links step removes the link, after which a second run finds the sign before what
    # follows it ("x < 3"), so this run judges it there too (#1833)
    readings = statistics.find_readings(printed, language)
    sign = printed[printed.index("x ") + 2]
    assert [(printed[r.start : r.end].strip(), r.words.strip()) for r in readings] == [(sign, said)]


@pytest.mark.parametrize(
    ("printed", "language"),
    [("It holds x = https://x.org/a.", "en"), ("Es gilt x = https://x.org/a.", "de")],
)
def test_a_sign_before_a_link_after_its_white_space_is_judged_past_it(
    printed: str, language: str
) -> None:
    # the links step removes the link with the white space before it, after which a second
    # run finds "x =." and reads no sign; a job that keeps its links reads it (#1853)
    document = make_document([(BlockKind.PARAGRAPH, printed)], language)
    assert STEP.find(document, StepContext(language)) == []
    kept = StepContext(language, switched_off=frozenset({Category.LINKS}))
    assert STEP.find(document, kept) != []


@pytest.mark.parametrize(
    "printed", ["a https://a.org/x- = 3", "4×https://a.org/x¸ = 3", "a https://a.org/x¨ = 3"]
)
def test_an_equals_sign_after_a_removed_link_is_judged_before_the_link(printed: str) -> None:
    # the links step removes the link, after which a second run finds "a = 3" and reads
    # "equals"; a job that keeps its links reads the link, and "=" stays as printed (#1989)
    document = make_document([(BlockKind.PARAGRAPH, printed)], "en")
    said = [edit.replacement.strip() for edit in STEP.find(document, StepContext("en"))]
    assert "equals" in said
    kept = StepContext("en", switched_off=frozenset({Category.LINKS}))
    assert "equals" not in [edit.replacement.strip() for edit in STEP.find(document, kept)]


@pytest.mark.parametrize(
    ("printed", "language", "said"),
    [
        # #2260 (ruling of 25 Dec 2026): a number on the next line followed by a unit is no
        # longer swallowed into a link ending in ".", so both runs keep the full stop and number
        (
            "Die = https://example.org/daten.\n95 %-KI",
            "de",
            "Die =. 95 Prozent Konfidenzintervall",
        ),
        ("Die = https://example.org/daten.\n95 % mehr", "de", "Die =. 95 Prozent mehr"),
        ("Die = https://example.org/daten.\n95 ‰ mehr", "de", "Die =. 95 Promille mehr"),
        ("Die = https://example.org/daten.\n95 € mehr", "de", "Die =. 95 Euro mehr"),
        ("Die = https://example.org/daten.\n95 °C mehr", "de", "Die =. 95 Grad Celsius mehr"),
        ("Die = https://example.org/daten.\n95 %", "de", "Die =. 95 Prozent"),
        ("Die = https://example.org/daten.\n95 m lang", "de", "Die =. 95 Meter lang"),
        # #2092 still applies where the link itself ends in digits right before a unit sign
        ("Die = https://example.org/daten/95 % mehr", "de", "Die gleich % mehr"),
        ("Die = https://example.org/daten/95 °C mehr", "de", "Die gleich Grad Celsius mehr"),
        # as before: a number left after the link is an operand, and a sign the units step
        # does not read (no number, a letter glued) stays a sign
        ("Die = https://example.org/x 95 %", "de", "Die gleich 95 Prozent"),
        ("Die = https://example.org/daten.\n95 %x mehr", "de", "Die = %x mehr"),
        ("Die = %-KI", "de", "Die = %-KI"),
        ("a = %", "de", "a = %"),
        ("Es gilt https://example.org/daten. = https://example.org/daten.", "de", "Es gilt. =."),
        ("The = https://example.org/data.\n95 % more", "en", "The =. 95 % more"),
    ],
)
def test_a_german_equals_sign_before_a_unit_sign_a_removed_link_took_the_number_of_is_read(
    printed: str, language: str, said: str
) -> None:
    # the units step reads the sign after the printed number, which the links step removes
    # with the link (D-170), so a second run sees the unit's word after "=" (#2092)
    context = StepContext(language)
    document = make_document([(BlockKind.PARAGRAPH, printed)], language)
    first = spoken_text(run_steps(document, context, strict=True).script())
    again = make_document([(BlockKind.PARAGRAPH, first)], language)
    assert first == said
    assert spoken_text(run_steps(again, context, strict=True).script()) == said


def test_a_sign_before_a_join_word_and_a_bracket_keeps_clear_of_the_white_space() -> None:
    # the citations step removes " and (Smith, 2019)" between two join words (#1853)
    printed = "x = and (Smith, 2019) and y"
    [reading] = statistics.find_readings(printed, "en")
    assert (reading.start, reading.end) == (1, 3)


@pytest.mark.parametrize(
    ("language", "word"),
    [
        (language, re.sub(r"\\(.)", r"\1", word))
        for language in sorted(STEP.languages)
        for word in CITATION_WORDS[language].join_words.split("|")
    ],
)
def test_the_join_words_a_citation_takes_along_are_the_citations_steps_own(
    language: str, word: str
) -> None:
    # read from the citations step's table, not a copy that could drift from it (#1874)
    printed = f"x = {word} (Smith, 2019) {word} y"
    assert statistics._join_word_goes(printed, 3, None, language)
    assert not statistics._join_word_goes("x = but (Smith, 2019) but y", 3, None, language)


@pytest.mark.parametrize(
    ("printed", "language"),
    [
        ("Es gilt x <siehe https://x.org/a.", "de"),  # "x <." on a second run
        ("It holds x <see https://x.org/a, here.", "en"),
    ],
)
def test_a_comparison_sign_glued_to_a_removed_link_before_no_operand_is_left(
    printed: str, language: str
) -> None:
    assert statistics.find_readings(printed, language) == []


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # a sign left as printed does not end the reading of the block: each later one is read
        ("<i>x</i> and p < .05", "<i>x</i> and p less than .05"),  # markup
        ("a >=> b and x = 3", "a >=> b and x equals 3"),  # an ASCII run
        ("A ⇒ . and x = 3", "A ⇒ . and x equals 3"),  # no operand after the arrow
        ("- ⇒ a and x = 3", "- ⇒ a and x equals 3"),  # a list bullet
        ("x = . and y = 3", "x = . and y equals 3"),  # no operand after the sign
        ("<(1, 2)> and x = 3", "<(1, 2)> and x equals 3"),  # angle brackets
        ("=1 and x ⇒ y", "=1 and x implies y"),  # nothing before the "="
        ("the CI of each and 95% CI [1, 2]", "the CI of each and 95% confidence interval 1 to 2"),
        # a sign inside the block's first tag is markup too; one right after a tag is read
        ("<a href=1> and x", "<a href=1> and x"),
        ("<i>≤ 3", "<i> less than or equal to 3"),
        # an "=" glued to a letter is no arrow ("=X" is no "=-")
        ("a =X", "a equals X"),
        # "<CI": glued to the sign, the reading starts without a space, so the sign stays
        # glued to a letter on a second run too (#253)
        ("x <CI = [1, 3]", "x <confidence interval equals 1 to 3"),
        ("a >CI: [1, 3] b", "a >confidence interval: 1 to 3 b"),
        # a percentage at the block start
        ("5% CIs overlap", "5% confidence intervals overlap"),
    ],
)
def test_signs_after_one_left_as_printed_are_still_read(printed: str, said: str) -> None:
    assert read(printed) == said


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("> 3", "greater than 3"),  # a ">" at the block start has no bracket before it
        ("x <(1 2", "x less than (1 2"),  # the bracket is never closed
        ("x <(a)", "x less than (a)"),  # the block ends at the closing bracket
        ("x <(a) y", "x less than (a) y"),  # no ">" after it
        ("x <((a) b)> y", "x <((a) b)> y"),  # nested brackets, one pair around them
        ("<(a)> b", "<(a)> b"),  # the "<" at the block start
        ("a" * 300 + " x <(1, 2)> y", "a" * 300 + " x <(1, 2)> y"),  # far into a block
        (
            "x <(" + "a" * (statistics._LOOK_ANGLE - 1) + ")> y",
            "x <(" + "a" * (statistics._LOOK_ANGLE - 1) + ")> y",
        ),
        (
            "x <(" + "a" * statistics._LOOK_ANGLE + ")> y",
            "x less than (" + "a" * statistics._LOOK_ANGLE + ") greater than y",
        ),
    ],
)
def test_angle_brackets_are_paired_within_their_reach(printed: str, said: str) -> None:
    """#1233: "<(…)>" stays as printed; a pair is looked for `_LOOK_ANGLE` characters far."""
    assert read(printed) == said


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("A\n⇒ B", "A ⇒ B"),  # a line start: a list bullet, even after a word
        ("so ⇒ then", "so implies then"),  # between prose words too (#867)
        ("where ⇒ marks", "where ⇒ marks"),  # a naming word at the block start
        ("Here ⇒ is", "Here ⇒ is"),  # with a capital
        ("so ⇒ den\u00adotes", "so ⇒ den\u00adotes"),  # a soft hyphen a second run drops
        ("foo_ab ⇒ marks", "foo_ab implies marks"),  # an identifier is no prose word
        ("aB ⇒ cd", "aB implies cd"),  # a capital after the first letter
        ("1ab ⇒ cd", "1ab implies cd"),  # a digit
        ("αβ ⇒ marks", "αβ implies marks"),  # Greek letters are symbols
        ("Ͱa ⇒ marks", "Ͱa implies marks"),  # the ends of the Greek block
        ("Ͽa ⇒ marks", "Ͽa implies marks"),
        ("ἀa ⇒ marks", "ἀa implies marks"),  # and of Greek Extended
        ("ἀἁ ⇒ marks", "ἀἁ implies marks"),
        # a word as long as the reach is no prose word
        (
            "a" * statistics._PROSE_REACH + " ⇒ " + "b" * statistics._PROSE_REACH,
            "a" * statistics._PROSE_REACH + " implies " + "b" * statistics._PROSE_REACH,
        ),
        # a numeric citation after a negation sign: only a German one with "," for decimals
        # and ";" between numbers is kept (#1246)
        ("So A ⇒ ¬[1,2].", "So A ⇒ ¬[1,2]."),
        ("¬A and B ⇒ ¬[1].", "not A and B ⇒ ¬[1]."),
        ("So A ⇒ ¬[1] ¬B.", "So A implies ¬[1] not B."),
    ],
)
def test_an_arrow_is_read_between_operands_and_named_between_prose_words(
    printed: str, said: str
) -> None:
    assert read(printed) == said


def test_a_soft_hyphen_is_part_of_a_prose_word_in_the_readings() -> None:
    """Other steps ask for the readings of the printed text, soft hyphens and all: "a­b" is
    the prose word "ab" there, as in the step's own edits, made without them."""
    assert statistics.find_readings("Let a­b ⇒ marks", "en") == []
    assert statistics.find_readings("Let wh­ere ⇒ marks", "en") == []
    assert read("Let a­b ⇒ marks") == "Let a­b ⇒ marks"


def test_no_more_than_the_joined_intervals_are_read() -> None:
    text = "CIs " + ", ".join(f"[{n}, {n + 1}]" for n in range(MAX_JOINED_INTERVALS + 2))
    said = ", ".join(f"{n} to {n + 1}" for n in range(MAX_JOINED_INTERVALS))
    rest = ", ".join(
        f"[{n}, {n + 1}]" for n in range(MAX_JOINED_INTERVALS, MAX_JOINED_INTERVALS + 2)
    )
    assert read(text) == f"confidence intervals {said}, {rest}"


def test_a_spaced_degrees_of_freedom_reading_takes_the_space() -> None:
    """ "t (34)" reads "t of 34" with one space: the edit starts at the space (#1120)."""
    document = make_document([(BlockKind.PARAGRAPH, "t (34) = 2.45")])
    edits = STEP.find(document, EN)
    assert (edits[0].span.start, edits[0].span.end, edits[0].replacement) == (1, 6, " of 34")


def test_a_german_sign_leaves_the_space_beside_it() -> None:
    """#101: in German the white space next to a sign stays out of its reading's span."""
    document = make_document([(BlockKind.PARAGRAPH, "A ⇒ B und x = 3")])
    assert [(e.span.start, e.span.end) for e in STEP.find(document, DE)] == [(2, 3), (12, 13)]


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # a left arrow's tail is looked for 16 characters back
        ("←" + "−" * 15 + "= 3", "←" + "−" * 15 + " gleich 3"),
        ("←" + "−" * 16 + "= 3", "←" + "−" * 16 + "= 3"),
        # a clock time is looked for 16 characters before "Uhr" (#970); past them "Uhr ⇒ ist"
        # names the arrow (#867)
        ("um 13:30 Uhr ⇒ ist", "um 13:30 Uhr daraus folgt ist"),
        ("um 13:30" + " " * 13 + "Uhr ⇒ ist", "um 13:30 Uhr ⇒ ist"),
    ],
)
def test_german_signs_look_back_a_short_way(printed: str, said: str) -> None:
    assert read_de(printed) == said


# "= Lab, < [Jane]\n[e.]https://x.org", the bracketed runs hidden: the comparison " <\n" is
# cut around "Jane", and its second piece, the line break, is the links step's (#567)
_CUT_BESIDE_A_LINK = "= Lab, < Jane\ne.https://x.org"
_HIDDEN_RUNS = {0: [(9, 13, "hidden"), (14, 16, "hidden")]}


def test_a_reading_cut_by_a_hidden_run_beside_a_link_is_proposed_in_no_piece() -> None:
    document = make_document([(BlockKind.PARAGRAPH, _CUT_BESIDE_A_LINK)], tags=_HIDDEN_RUNS)
    assert [edit for edit in STEP.find(document, EN) if edit.span.start < 9] == []
    assert spoken_text(run_steps(document, EN).script()) == "= Lab, <"


def test_a_reading_cut_by_a_hidden_run_is_proposed_whole_with_links_switched_off() -> None:
    document = make_document([(BlockKind.PARAGRAPH, _CUT_BESIDE_A_LINK)], tags=_HIDDEN_RUNS)
    context = StepContext("en", switched_off=frozenset({Category.LINKS}))
    edits = [edit for edit in STEP.find(document, context) if edit.span.start < 14]
    assert [(edit.span.start, edit.span.end, edit.replacement) for edit in edits] == [
        (6, 8, " less than "),
        (13, 14, ""),
    ]


def test_a_reading_cut_by_a_hidden_run_with_no_link_beside_it_is_still_read() -> None:
    document = make_document(
        [(BlockKind.PARAGRAPH, "It holds for x < Jane\n5 only.")], tags={0: [(17, 21, "hidden")]}
    )
    edits = STEP.find(document, EN)
    assert [(edit.span.start, edit.span.end) for edit in edits] == [(14, 16), (21, 22)]
    assert spoken_text(run_steps(document, EN).script()) == "It holds for x less than 5 only."


@pytest.mark.parametrize(
    ("kind", "off", "said"),
    [
        (BlockKind.PARAGRAPH, frozenset(), "x less than -3 y"),
        # the line-end hyphens step leaves a table read as prose and a job with the
        # characters switched off as printed: a second run finds the line break there too
        (BlockKind.TABLE, frozenset({Category.TABLES_AND_FIGURES}), "x <- 3 y"),
        (BlockKind.PARAGRAPH, frozenset({Category.CHARACTERS}), "x <- 3 y"),
    ],
)
def test_a_minus_at_a_line_end_after_a_sign_is_judged_as_the_hyphens_step_leaves_it(
    kind: BlockKind, off: frozenset[Category], said: str
) -> None:
    # the line-end hyphens step keeps "<-\n3" as "<-3", so "-" is a minus glued to its
    # number, not an arrow's tail, where that step reaches the block (#2153)
    document = make_document([(kind, "x <-\n3 y")])
    first = spoken_text(run_steps(document, EN, switched_off=off, strict=True).script())
    assert first == said
    again = make_document([(kind, first)])
    assert spoken_text(run_steps(again, EN, switched_off=off, strict=True).script()) == first
