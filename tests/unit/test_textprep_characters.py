"""Characters read as plain text (IN-04, FX-04, D-151, D-153, #65): unit and property tests."""

import unicodedata

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from sci2audio.core import BlockKind, EditKind, Span, apply_edits
from sci2audio.testing import check_text_step, make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, UnicodeStep, run_steps, spoken_text
from sci2audio.textprep.characters import (
    INVISIBLE,
    SOFT_HYPHEN,
    _read_on,
    _variables,
    maths_letters_plain,
)
from sci2audio.textprep.notation import fold, italic, slanted_letter

EN = StepContext("en")
STEP = UnicodeStep()


def edits_of(text: str) -> list[tuple[Span, EditKind, str, str]]:
    document = make_document([(BlockKind.PARAGRAPH, text)])
    return [(e.span, e.kind, e.replacement, e.reason) for e in STEP.find(document, EN)]


def read(text: str) -> str:
    document = make_document([(BlockKind.PARAGRAPH, text)])
    return spoken_text(apply_edits(document, STEP.find(document, EN)))


def test_a_ligature_is_replaced_by_its_letters() -> None:
    assert edits_of("Andro\ufb00 and \ufb01ve") == [
        (Span(0, 5, 6), EditKind.REPLACE, "ff", 'ligature "\ufb00" read as "ff"'),
        (Span(0, 11, 12), EditKind.REPLACE, "fi", 'ligature "\ufb01" read as "fi"'),
    ]


@pytest.mark.parametrize(
    ("ligature", "letters"),
    [("\ufb00", "ff"), ("\ufb01", "fi"), ("\ufb02", "fl"), ("\ufb03", "ffi"),
     ("\ufb04", "ffl"), ("\ufb05", "st"), ("\ufb06", "st")],
)  # fmt: skip
def test_every_latin_ligature(ligature: str, letters: str) -> None:
    assert read(f"x{ligature}y") == f"x{letters}y"


def test_neighbouring_math_letters_are_one_edit() -> None:
    # MATHEMATICAL BOLD CAPITAL A, BOLD SMALL X
    assert edits_of("Let \U0001d400\U0001d431 be") == [
        (
            Span(0, 4, 6),
            EditKind.REPLACE,
            "Ax",
            'mathematical characters "\U0001d400\U0001d431" read as "Ax"',
        )
    ]


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("\U0001d465", "x"),  # MATHEMATICAL ITALIC SMALL X
        ("\U0001d6fc", "\u03b1"),  # MATHEMATICAL ITALIC SMALL ALPHA: Greek stays Greek
        ("\U0001d7cf", "1"),  # MATHEMATICAL BOLD DIGIT ONE
        ("\u2113", "l"),  # SCRIPT SMALL L
        ("\u210e", "h"),  # PLANCK CONSTANT, the italic h
        ("\u211d", "R"),  # DOUBLE-STRUCK CAPITAL R
    ],
)
def test_math_letters_fold_to_plain_letters(printed: str, spoken: str) -> None:
    assert read(f"on {printed} only") == f"on {spoken} only"


@pytest.mark.parametrize(
    "kept",
    [
        "\u210f",  # PLANCK CONSTANT OVER TWO PI: folds to a letter with a stroke, a symbol
        "\u2139",  # INFORMATION SOURCE
        "\u2116",  # NUMERO SIGN: folds to two letters
        "\u2135",  # ALEF SYMBOL: not a Latin letter
        "\u2202",  # PARTIAL DIFFERENTIAL: a symbol (#68)
        "\u03c0",  # a plain Greek letter
        "\u0131",  # dotless i on its own (Turkish)
        "\ufffd",  # a glyph the PDF could not map: the extraction report shows it
        "\u200d",  # ZERO WIDTH JOINER: emoji and some scripts need it
        "\u200c",  # ZERO WIDTH NON-JOINER
    ],
)
def test_symbols_and_needed_characters_are_left_alone(kept: str) -> None:
    assert edits_of(f"a {kept} b") == []


def test_soft_hyphens_are_removed_and_join_a_word_at_a_line_end() -> None:
    assert edits_of(f"extra{SOFT_HYPHEN}ordinary re{SOFT_HYPHEN}\nported") == [
        (Span(0, 5, 6), EditKind.REMOVE, "", "soft hyphen not read"),
        (Span(0, 17, 19), EditKind.REMOVE, "", "soft hyphen at a line end: the word is joined"),
    ]
    assert read(f"extra{SOFT_HYPHEN}ordinary re{SOFT_HYPHEN}\nported") == ("extraordinary reported")


def test_two_soft_hyphens_in_a_row_are_one_edit_and_a_line_end_ends_the_run() -> None:
    text = f"a{SOFT_HYPHEN}{SOFT_HYPHEN}b{SOFT_HYPHEN}\n{SOFT_HYPHEN}c"
    assert [edit[0] for edit in edits_of(text)] == [Span(0, 1, 3), Span(0, 4, 6), Span(0, 6, 7)]
    assert read(text) == "abc"


def test_invisible_characters_are_removed_with_their_names() -> None:
    assert edits_of("data\u200bset\u2060\ufeff ok") == [
        (
            Span(0, 4, 5),
            EditKind.REMOVE,
            "",
            "invisible character not read: U+200B ZERO WIDTH SPACE",
        ),
        (
            Span(0, 8, 10),
            EditKind.REMOVE,
            "",
            "invisible character not read: U+2060 WORD JOINER, U+FEFF ZERO WIDTH NO-BREAK SPACE",
        ),
    ]  # fmt: skip


@pytest.mark.parametrize("char", sorted(INVISIBLE))
def test_every_invisible_character_is_removed(char: str) -> None:
    assert read(f"a{char}b") == "ab"
    assert unicodedata.category(char) == "Cf"  # all format characters, none is white space
    assert not char.isspace()


@pytest.mark.parametrize(
    "space", ["\u00a0", "\u2002", "\u2009", "\u200a", "\u202f", "\u205f", "\u3000", "\t"]
)
def test_white_space_gets_no_edit_and_reads_as_one_plain_space(space: str) -> None:
    """D-151: every kind of space is already one plain space for the voice."""
    assert edits_of(f"Groups{space}A and B") == []
    assert read(f"Groups{space}A") == "Groups A"


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("Garc\u00b4\u0131a", "Garc\u00eda"),  # Garc´ıa: TeX accent on a dotless i
        ("G\u00a8obel", "G\u00f6bel"),  # G¨obel
        ("\u02daAkerman", "\u00c5kerman"),  # ˚Akerman, at the start of a word
        ("Hovan\u02c7c\u00b4\u0131k", "Hovan\u010d\u00edk"),  # two accents, one edit
        ("Fran\u00b8cois", "Fran\u00e7ois"),  # Fran¸cois: cedilla
        ("Nguy\u02c6en", "Nguy\u00ean"),  # a circumflex inside a word
        ("Pi\u00b4echon", "Pi\u00e9chon"),
        ("Zelezn\u00b4y,", "Zelezn\u00fd,"),
    ],
)
def test_an_accent_set_apart_is_read_with_its_letter(printed: str, spoken: str) -> None:
    assert read(printed) == spoken


def test_the_accent_edit_names_what_was_printed() -> None:
    assert edits_of("Garc\u00b4\u0131a") == [
        (
            Span(0, 4, 6),
            EditKind.REPLACE,
            "\u00ed",
            'accent printed apart from its letter: "\u00b4\u0131" read as "\u00ed"',
        )
    ]


@pytest.mark.parametrize(
    "printed",
    [
        "the \u02c6j operator",  # a hat on a symbol in maths
        "\u02c6\u03c1 and L\u02c6",  # on a Greek letter, and after the letter
        "it\u00b4s the children\u00b4s and we\u00b4re",  # an acute used as an apostrophe
        "the mean \u00afx",  # x with macron has no single character
    ],
)
def test_accents_that_are_not_on_a_letter_are_left_alone(printed: str) -> None:
    assert edits_of(printed) == []


def test_an_accent_next_to_an_accent_without_a_letter_is_not_read() -> None:
    # #1350: no accent before another is kept for itself, so neither stands on a letter
    assert edits_of("\u00b4\u00b4") == [
        (Span(0, 0, 1), EditKind.REMOVE, "", 'accent mark "\u00b4" without its letter not read'),
        (Span(0, 1, 2), EditKind.REMOVE, "", 'accent mark "\u00b4" without its letter not read'),
    ]


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("G\u00a8\u00b4uter", "G\u01d8ter"),  # both stand on the letter: one character
        ("G\u00b4\u00a8uter", "G\u01d8ter"),  # printed in the other order
        ("G\u00a8\u00a8uter", "G\u00fcter"),  # a doubled accent makes none with it
        ("the mean \u00b4\u00afx", "the mean \u00afx"),  # x with macron has none either
        ("Garc\u00b4\u00b4\u0131a", "Garc\u00eda"),
    ],
)
def test_an_accent_before_an_accent_stands_on_the_letter_only_if_they_make_one_character(
    printed: str, said: str
) -> None:
    # #1350: else it is not read, as a second run would find it beside the accented letter
    assert read(printed) == said


def test_a_stray_accent_is_not_read() -> None:
    assert edits_of("Marasovic, \u00b4 Swabha") == [
        (Span(0, 11, 12), EditKind.REMOVE, "", 'accent mark "\u00b4" without its letter not read')
    ]
    assert read("Noah A \u00b4\nSmith and \u02c7\nJ. Sinova") == "Noah A Smith and J. Sinova"


@pytest.mark.parametrize("after", [" Swabha", ", Swabha", "", ") Swabha", "? Swabha"])
def test_an_acute_after_its_letter_is_not_read(after: str) -> None:
    assert edits_of(f"Marasovic\u00b4{after}") == [
        (Span(0, 9, 10), EditKind.REMOVE, "", 'accent mark "\u00b4" without its letter not read')
    ]


@pytest.mark.parametrize(
    "printed",
    [
        "x\u02dc y",  # a tilde, a circumflex, a macron or a diaeresis may decorate a symbol
        "i\u02c6 acts",
        "x\u00af y",
        "Marasovic\u00a8 Swabha",
        "x\u2082\u00b4 y",  # a subscript digit is no superscript
    ],
)
def test_other_accents_after_a_letter_stay(printed: str) -> None:
    assert edits_of(printed) == []


_CODE = [
    "$HOME", "-v", "~/bin", "./run.sh", ".git", "#include", "@user", "*args", "_private",
    "<div>", "%d", "--help", "$ make", "(a, b)", "[x]", "{}", '"x"', "...", "!=", "==", ".",
    "'", "don't", "it's", "print('hi')", "f('a')", "grep 'x' f",
]  # fmt: skip


@pytest.mark.parametrize("language", ["en", "de"])
@pytest.mark.parametrize(
    "printed",
    [
        *(f"Set `{code}` first." for code in _CODE),
        "Marasovic` Swabha", "Marasovic`, Swabha", "TeX ``quote'' and Marasovic` Swabha",
        "i.e.` y", "5\u00b0` y", "f(x)` y", "5` y", "00X` y", "x (Smith, 2019)` y",
        "see x`https://a.org/x", "a , ` b",
    ],
)  # fmt: skip
def test_a_grave_is_never_dropped(printed: str, language: str) -> None:
    # a grave composes onto nothing this step reads, and its lone form is #1332
    document = make_document([(BlockKind.PARAGRAPH, printed)])
    assert STEP.find(document, StepContext(language)) == []


def test_an_acute_beside_a_grave_is_judged_as_beside_any_sign() -> None:
    assert read("a \u00b4` b") == "a ` b"
    assert read("a`\u00b4 b") == "a` b"
    assert read("x\u00b4` y") == "x` y"


def test_an_acute_glued_before_a_link_is_judged_as_after_the_link() -> None:
    # the links step removes the link, after which a second run finds the acute at the end
    assert read("Marasovic\u00b4https://a.org/x") == "Marasovichttps://a.org/x"


@pytest.mark.parametrize(
    ("printed", "language"),
    [
        ("Es ist x\u00b8(siehe https://x.org/a)Lee.", "de"),
        ("Es ist Wert\u00b4(siehe https://x.org/a)e hier.", "de"),
        ("Es gilt x <\u00b4(siehe https://x.org/a)3 hier.", "de"),
        ("It is x\u00b8(see https://x.org/a)Lee here.", "en"),
        ("It is Wert\u00b4(see https://x.org/a)e here.", "en"),
        ("It holds x <\u00b4(see https://x.org/a)3 here.", "en"),
    ],
)
def test_an_accent_glued_before_a_removed_link_glued_to_a_word_is_not_read(
    printed: str, language: str
) -> None:
    # the links step removes the link, after which a second run would join the accent to
    # the letter after it, which this run cannot do across the link: as before a citation
    # (#1329), it is not read (#1833)
    document = make_document([(BlockKind.PARAGRAPH, printed)])
    at = printed.index("(") - 1
    assert [(e.span, e.kind) for e in STEP.find(document, StepContext(language))] == [
        (Span(0, at, at + 1), EditKind.REMOVE)
    ]


def first_and_second_run(text: str, language: str) -> tuple[str, str]:
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    context = StepContext(language)
    first = run_steps(document, context, strict=True)
    assert not first.problems
    second = run_steps(rebuilt_from_script(document, first.script()), context, strict=True)
    return spoken_text(first.script()), spoken_text(second.script())


@pytest.mark.parametrize(
    ("printed", "language", "said"),
    [
        # a dropped accent glued after the abbreviation (#2194)
        ("\u00b4z.B.\u02c6", "de", "zum Beispiel"),
        ("\u00b4z.B.\u02c6 hier", "de", "zum Beispiel hier"),
        ("\u00b4u.a.\u02c6", "de", "unter anderem"),
        ("\u00b4z.B.\u02c6\u00af\u02dd", "de", "zum Beispiel"),
        ("\u00b8d.h.\u02c7\u02daSch", "de", "das hei\u00dft\u02daSch"),
        ("\u00b4e.g.\u02c6", "en", "for example"),
        ("\u00b4i.e.\u02c6 here", "en", "that is here"),
        # already read the same before #2194
        ("\u00b4z.B.", "de", "zum Beispiel"),
        ("z.B.\u02c6", "de", "zum Beispiel"),
        ("d.h.\u02c7\u02daSch", "de", "das hei\u00dft\u02daSch"),
        ("\u00b4e.g.", "en", "for example"),
        # a reading that holds the accent with its letter reads the accent too
        ("It is 5 \u02daA here.", "en", "It is 5 angstroms here."),
        ("Es sind 5 \u02daA hier.", "de", "Es sind 5 \u00c5ngstr\u00f6m hier."),
    ],
)
def test_an_accent_before_an_abbreviation_another_step_reads_is_not_read_on_both_runs(
    printed: str, language: str, said: str
) -> None:
    # the abbreviations step reads the text without the accents this step drops, so the
    # accent before it is judged in that text too: a dropped accent glued after "z.B." does
    # not stop the abbreviation there (#1329, #2194)
    assert first_and_second_run(printed, language) == (said, said)


def test_an_acute_after_a_superscript_digit_is_not_read() -> None:
    # "²" is read "squared", after which a second run finds the acute after a letter
    assert read("R\u00b2\u00b4 = 0.5") == "R\u00b2 = 0.5"
    assert read("the m\u00b2\u00b4 here") == "the m\u00b2 here"


def test_an_acute_after_a_digit_another_step_reads_as_words_is_not_read() -> None:
    # "m3" is read "cubic metres", after which a second run finds the acute after a letter
    assert read("It is 5 m3\u00b4 here.") == "It is 5 m3 here."
    assert read("It is 3\u00b4 here.") == "It is 3\u00b4 here."
    # only the acute: a tilde, diaeresis or macron there may decorate a symbol in maths
    for accent in "\u02dc\u00a8\u00af":
        assert read(f"x\u00b2{accent} y") == f"x\u00b2{accent} y"
        assert read(f"It is 5 m3{accent} here.") == f"It is 5 m3{accent} here."


def test_an_accent_after_a_letter_the_units_step_reads_as_words_is_not_read() -> None:
    # "00X" and a cedilla read "00 times" and the cedilla else, which a second run drops (#550)
    assert edits_of("00X\u00b8") == [
        (Span(0, 3, 4), EditKind.REMOVE, "", 'accent mark "\u00b8" without its letter not read')
    ]


def test_an_apostrophe_accent_is_judged_as_the_text_will_be_read() -> None:
    """Found by Hypothesis: a soft hyphen after "it´s" hid that a letter follows."""
    assert edits_of("it\u00b4s\nnext") == []
    assert read(f"\ufb00\u00b4s{SOFT_HYPHEN}\ufb00") == "ff\u015bff"
    assert read("\ufb00\u00b4s\u00b4a") == "ff\u015b\u00e1"  # an accent does not end the word


def test_unread_characters_between_an_accent_and_its_letter_are_looked_through() -> None:
    assert read(f"Garc\u00b4{SOFT_HYPHEN}\n\u0131a") == "Garc\u00eda"
    assert read("x \u00b4\u200b y") == "x y"
    # and between the letter before and the accent: a hat inside a word is read (mutation run)
    assert read(f"a t{SOFT_HYPHEN}\n\u02c6ete here") == "a t\u00eate here"
    assert read(f"a t\u200b{SOFT_HYPHEN}\n\u02c6ete here") == "a t\u00eate here"


def test_every_block_kind_is_cleaned() -> None:
    document = make_document(
        [(kind, "\ufb01") for kind in BlockKind if kind is not BlockKind.FIGURE]
    )
    assert len(STEP.find(document, EN)) == len(document.blocks)


def test_it_runs_for_every_language() -> None:
    assert STEP.handles("de")
    assert STEP.handles("en-GB")


# Property tests: text built mostly from the characters the step is about, so that most
# examples exercise it.
SPECIAL = [
    "\ufb00", "\ufb01", "\ufb03", "\U0001d400", "\U0001d465", "\U0001d6fc", "\u2113", "\u211d",
    "\u210f", SOFT_HYPHEN, f"{SOFT_HYPHEN}\n", "\u200b", "\u2060", "\ufeff", "\u200d",
    "\u00b4", "\u00a8", "\u02c6", "\u02c7", "\u0131", "\u00a0", "\u2009",
]  # fmt: skip
PLAIN = ["a", "e", "s", "t", "A", " ", "\n", ".", "-", "1", "\u03c1"]
texts = st.lists(st.sampled_from(SPECIAL) | st.sampled_from(PLAIN), max_size=30).map("".join)
NOT_LEFT = {SOFT_HYPHEN, *INVISIBLE, "\ufb00", "\ufb01", "\ufb03", "\U0001d400", "\U0001d465"}


@given(st.lists(texts, min_size=1, max_size=3))
@example(blocks=["\ufb00\u00ad1\U0001d465"])  # a soft hyphen is no gap before "1𝑥" (#1780)
@example(blocks=["\u00b4\u0131.e."])  # its look ahead met a form not listed (#2932)
def test_the_step_keeps_the_contract_on_any_text(blocks: list[str]) -> None:
    document = make_document([(BlockKind.PARAGRAPH, text) for text in blocks])
    check_text_step(STEP, [document], allow_ask=False)  # valid spans, same edits, idempotent


@given(texts)
def test_no_ligature_math_letter_soft_hyphen_or_invisible_character_is_left(text: str) -> None:
    spoken = read(text)
    # a slanted letter after a number that the units step reads once plain is a variable,
    # left as printed on both runs (#1087; "1𝑥" plain is "1 times" on a second run, #1730)
    variables = {text[at] for at in _variables(text, "en")}
    assert not set(spoken) & NOT_LEFT - variables
    if "\U0001d6fc" not in variables:
        assert "\U0001d6fc" not in spoken  # math alpha folded to the Greek letter


@given(texts)
def test_edits_only_remove_or_replace_and_never_touch_plain_characters(text: str) -> None:
    document = make_document([(BlockKind.PARAGRAPH, text)])
    for edit in STEP.find(document, EN):
        assert edit.kind in (EditKind.REMOVE, EditKind.REPLACE)
        changed = text[edit.span.start : edit.span.end]
        # every edit starts on a character it is about; plain text is only taken along as
        # the letter under an accent or the line break after a soft hyphen
        assert changed[0] not in PLAIN
        assert edit.reason.strip()


def test_a_maths_hat_inside_a_word_is_left_alone() -> None:
    """#98: in liu, "v\N{MODIFIER LETTER CIRCUMFLEX ACCENT}y" is the hat of v,
    not "y" with a circumflex."""
    liu = "1/2{L\N{MODIFIER LETTER CIRCUMFLEX ACCENT} z, v\N{MODIFIER LETTER CIRCUMFLEX ACCENT}y}"
    assert edits_of(liu) == []
    accented = "J\N{ACUTE ACCENT}er\N{MODIFIER LETTER CIRCUMFLEX ACCENT}ome"
    assert (
        read(accented)
        == "J\N{LATIN SMALL LETTER E WITH ACUTE}r\N{LATIN SMALL LETTER O WITH CIRCUMFLEX}me"
    )


def test_a_letterlike_symbol_that_looks_like_its_letter_is_named() -> None:
    """#98: 'read "K" as "K"' would look like an edit that does nothing."""
    assert edits_of("at 300 \N{KELVIN SIGN} only")[0][3] == (
        'mathematical characters U+212A KELVIN SIGN read as "K"'
    )
    assert edits_of("on \N{SCRIPT SMALL L}")[0][3] == (
        'mathematical characters U+2113 SCRIPT SMALL L read as "l"'
    )


def test_an_accent_after_a_ligature_reads_the_same_on_a_second_run() -> None:
    """#160: the acute before "ℓ" is no apostrophe of "'ll", because the "ˇℓ" after it
    reads "ľ"; so it is composed on the first run, as on the second."""
    first = read("\ufb00\u00b4\u2113\u02c7\u2113")
    assert first == "ff\u013a\u013e"
    assert read(first) == first


def test_an_apostrophe_accent_before_a_contraction_stays() -> None:
    assert read("it\u00b4ll go") == "it\u00b4ll go"
    assert read("it\u00b4s fine") == "it\u00b4s fine"


@pytest.mark.parametrize(
    ("text", "read_on"),
    [  # what the contraction check sees after an acute (#160, #208)
        ("\u2113\u02c7\u2113", "l\u013e"),  # a math letter folded, an accent composed
        ("\u02c7\u0131", "\u01d0"),  # TeX's dotless i takes the accent as "i"
        ("\u00b4q", "q"),  # no single letter for "q" with an acute: the accent is dropped
        ("\u00b4\u00fc", "\u00fc"),  # only a plain letter takes an accent, as in the step
        ("\u02c7l\u00ads", "\u013es"),  # a soft hyphen after the composed letter is unread
    ],
)
def test_reading_on_composes_accents_as_the_step_does(text: str, read_on: str) -> None:
    assert _read_on(text, 0) == read_on


SLANTED_M = "\U0001d45a"  # MATHEMATICAL ITALIC SMALL M
BOLD_M = "\U0001d426"  # MATHEMATICAL BOLD SMALL M: upright


@pytest.mark.parametrize(
    "text",
    [
        f"where 2 {SLANTED_M} + 1 holds.",
        f"a 3-{SLANTED_M} pole",
        f"({SLANTED_M} is no unit, 5 {SLANTED_M} may be)",
        f"it is 5 {SLANTED_M}² big",
        "with 5 \U0001d441 samples",  # italic N
        "is 5 \U0001d4c1 full",  # script l
        "over 5 \U0001d6fa load",  # italic capital omega
        "so 1\U0001d465 here",  # glued italic x: plain, a second run reads "times" (#1730)
    ],
)
def test_a_slanted_letter_a_second_run_would_read_as_a_unit_stays_as_printed(text: str) -> None:
    """#1087: slanted after a number it is a variable to the units step on every run; plain,
    a second run would read a unit."""
    document = make_document([(BlockKind.PARAGRAPH, text)])
    spans = [(e.span.start, e.span.end) for e in STEP.find(document, EN)]
    kept = max(at for at, char in enumerate(text) if char > "\U0001d3ff")
    assert all(not start <= kept < end for start, end in spans)
    assert read(text)[kept] == text[kept]
    earlier = [at for at, char in enumerate(text[:kept]) if char > "\U0001d3ff"]
    assert all(read(text)[at].isascii() for at in earlier)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        (f"speed {SLANTED_M} and 5 \U0001d467", "speed m and 5 z"),  # no number, no unit
        (f"5 {BOLD_M} long", "5 m long"),  # upright: the units step reads it, here it is "m"
        (f"5 {BOLD_M}/\U0001d460", "5 m/s"),  # further into a unit
        (f"5 {SLANTED_M} \U0001d45b terms", f"5 {SLANTED_M} n terms"),
        (f"5 kg {SLANTED_M}", "5 kg m"),  # after a unit, not a number
        (f"5   {SLANTED_M}", "5 m"),  # too far from its number for a unit
        (f"12{SLANTED_M}", "12m"),  # glued: no unit to the units step
    ],
)
def test_every_other_maths_letter_is_still_read_plain(printed: str, spoken: str) -> None:
    assert read(printed) == spoken


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        # "ff1x" is one word to the units step, which reads through the soft hyphen: no
        # "times", so the letter is read plain, as in "12m" (#1780)
        ("\ufb00\u00ad1\U0001d465", "ff1x"),
        ("ab\u200b1\U0001d465", "ab1x"),
        # "1x" is "1 times" once the zero-width space is gone: a variable, kept (#1087)
        ("1\u200b\U0001d465", "1\U0001d465"),
        (f"where 2\u00ad {SLANTED_M} + 1", f"where 2 {SLANTED_M} + 1"),
    ],
)
def test_a_slanted_letter_is_judged_without_the_clean_up_characters(
    printed: str, spoken: str
) -> None:
    """#1780: the units step reads through the characters this step removes, so whether it
    would read the plain letter is judged as a second run finds the text."""
    first = read(printed)
    assert first == spoken
    assert read(first) == first


def test_a_block_full_of_slanted_letters_is_read_once_and_keeps_them() -> None:
    text = f"where 2 {SLANTED_M} + 1 holds. " * 2000
    assert read(text) == text.strip()


def read_in(text: str, language: str) -> str:
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    return spoken_text(apply_edits(document, STEP.find(document, StepContext(language))))


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "after 2 ℎ later."),  # the italic h, U+210E
        ("en", "with 5 ℊ of it"),  # script g
        ("en", "with 5 ℒ of it"),  # script capital L
        ("en", "with 5 ℕ of it"),  # double-struck N
        ("en", "a 2 ⅆ grid"),  # double-struck italic d
        ("de", "Es dauert 2 ℎ hier."),
    ],
)
def test_a_letterlike_slanted_letter_a_second_run_would_read_as_a_unit_stays(
    language: str, text: str
) -> None:
    """#1709: the letters of the slanted alphabets that Unicode keeps among the letterlike
    symbols are variables after a number, as #1087 keeps the others."""
    assert read_in(text, language) == text


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", f"per {SLANTED_M} of it"),
        ("en", "per ℎ here"),
        ("de", f"pro {SLANTED_M} hier"),
        ("de", f"je {SLANTED_M} hier"),
    ],
)
def test_a_slanted_letter_after_per_stays_a_variable(language: str, text: str) -> None:
    """#1709: plain, a second run would read the unit the units step reads after "per"."""
    assert read_in(text, language) == text


@pytest.mark.parametrize(
    ("language", "printed", "spoken"),
    [
        ("en", f"super {SLANTED_M} here", "super m here"),  # no "per" word
        ("en", f"per {SLANTED_M}{SLANTED_M} here", "per mm here"),  # the units step's to read
        ("en", "per \U0001d467 here", "per z here"),  # no unit plain either
        ("de", f"per {SLANTED_M} hier", "per m hier"),  # not a German word before a unit
        ("en", "the ℓ₂ norm", "the l₂ norm"),  # the litre sign after no number
        ("en", "the ℎ of it", "the h of it"),  # after no number
    ],
)
def test_other_slanted_and_letterlike_letters_are_still_read_plain(
    language: str, printed: str, spoken: str
) -> None:
    assert read_in(printed, language) == spoken


@pytest.mark.parametrize("language", ["en", "de"])
def test_a_texts_maths_letters_read_plain_but_those_the_step_keeps(language: str) -> None:
    """#1772: what a second run makes of a text written somewhere else, such as a long form
    said at a use: the step's own reading of its maths letters, same length."""
    text = "\U0001d45a Mean, 2 \U0001d45a + 1, \U0001d426 and ℎ at 5 ℎ"
    plain = maths_letters_plain(text, language)
    assert plain == "m Mean, 2 \U0001d45a + 1, m and h at 5 ℎ"
    paper = make_document([(BlockKind.PARAGRAPH, text)], language)
    assert spoken_text(apply_edits(paper, STEP.find(paper, StepContext(language)))) == plain
    assert maths_letters_plain("plain 2 m", language) == "plain 2 m"


@pytest.mark.parametrize("letter", "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")
def test_each_ascii_letter_has_an_italic_form(letter: str) -> None:
    """#1772: the form the units step writes a plain letter chosen a variable in."""
    written = italic(letter)
    assert slanted_letter(written)
    assert fold(written) == letter
