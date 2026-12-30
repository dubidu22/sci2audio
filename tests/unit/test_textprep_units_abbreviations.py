"""The units and abbreviations steps (#68, D-227 to D-243) and their word lists.

Each rule is pinned on short texts: what is read, and what is left as printed. The English
regression cases (`tests/regression/english.toml`) hold the same rules end to end; the
corpus snapshots show them on the papers.
"""

import os
import random
import unicodedata

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from linear_time import assert_linear

from sci2audio.core import (
    Block,
    BlockKind,
    Box,
    Content,
    Document,
    Edit,
    EditKind,
    Page,
    Part,
    Source,
    SourceFormat,
    Span,
    TextLine,
    TextRun,
    check_edits,
)
from sci2audio.testing import check_text_step, make_document
from sci2audio.testing.regression import Case, read_twice
from sci2audio.textprep import (
    AbbreviationStep,
    Category,
    Stage,
    StepContext,
    UnitStep,
    readings,
    run_steps,
    spoken_text,
    wording_for,
)
from sci2audio.textprep.numbers_de import _NOUN_ENDINGS
from sci2audio.textprep.units import _compiled
from sci2audio.textprep.wordlists import (
    abbreviations,
    opens_sentence,
    parse_abbreviations,
    parse_sentence_openers,
    parse_units,
    region_of,
    sentence_openers,
    units,
)

EN = StepContext("en")
UNITS = UnitStep()
ABBREVIATIONS = AbbreviationStep()


@pytest.fixture(autouse=True)
def _read_afresh() -> None:
    """Each test reads with the code it tests: the compiled lists and the units readings are
    kept for the process, and a mutation run forks its workers from a process whose test run
    filled them, so a mutant would otherwise meet only the answers of the unmutated code."""
    _compiled.cache_clear()
    readings._read.cache_clear()


def said(
    step: UnitStep | AbbreviationStep, text: str, kind: BlockKind = BlockKind.PARAGRAPH
) -> str:
    """The block's text as read with only this step's edits."""
    document = make_document([(kind, text)])
    run = run_steps(document, EN, steps=(step,), strict=True)
    return spoken_text(run.script())


# ---- word lists ---------------------------------------------------------------------------


def test_the_english_and_german_lists_load_and_other_languages_have_none() -> None:
    listed = abbreviations("en-GB")
    assert listed is not None
    assert len(listed) > 30
    table = units("en")
    assert table is not None
    assert len(table.units) > 80
    assert table.magnitudes == {"K": "thousand", "k": "thousand", "M": "million",
                                "B": "billion", "bn": "billion", "tn": "trillion"}  # fmt: skip
    assert abbreviations("fr") is None
    assert units("fr") is None
    german = units("de-AT")
    assert german is not None
    assert len(german.units) > 70
    assert german.decimal == ","
    assert german.magnitudes == {}
    assert all(unit.gender in ("m", "f", "n") for unit in german.units)
    assert table.decimal == "."
    assert table.ones == {}
    listed_de = abbreviations("de")
    assert listed_de is not None
    assert len(listed_de) > 60


def test_the_label_words_of_the_notices_read_as_the_abbreviation_list() -> None:
    """#64's notices and this step read every short label word the same way (D-235)."""
    listed = abbreviations("en")
    assert listed is not None
    reads = {form: entry.reads for entry in listed for form in entry.printed}
    for short, full in wording_for("en").label_words.items():
        assert reads[short] == full, short


# every unit an en-US job names otherwise than any other English job, by its first printed
# form: the American names (#114)
AMERICAN = {
    "m": ("meter", "meters"),
    "km": ("kilometer", "kilometers"),
    "Nm": ("newton meter", "newton meters"),
    "cm": ("centimeter", "centimeters"),
    "mm": ("millimeter", "millimeters"),
    "µm": ("micrometer", "micrometers"),
    "nm": ("nanometer", "nanometers"),
    "dm": ("decimeter", "decimeters"),
    "L": ("liter", "liters"),
    "mL": ("milliliter", "milliliters"),
    "µL": ("microliter", "microliters"),
    "dL": ("deciliter", "deciliters"),
    "hL": ("hectoliter", "hectoliters"),
    "nL": ("nanoliter", "nanoliters"),
    "mmHg": ("millimeter of mercury", "millimeters of mercury"),
    "kNm": ("kilonewton meter", "kilonewton meters"),
    "pkm": ("passenger kilometer", "passenger kilometers"),
    "tkm": ("tonne kilometer", "tonne kilometers"),
    "fL": ("femtoliter", "femtoliters"),
    "cL": ("centiliter", "centiliters"),
}


@pytest.mark.parametrize("tag", ["en-US", "en-us", "en-Latn-US"])
def test_an_en_us_tag_names_exactly_the_american_units_otherwise(tag: str) -> None:
    british, american = units("en"), units(tag)
    assert british is not None
    assert american is not None
    assert [unit.printed for unit in american.units] == [unit.printed for unit in british.units]
    named_otherwise = {
        ours.printed[0]: (ours.singular, ours.plural)
        for ours, theirs in zip(american.units, british.units, strict=True)
        if ours != theirs
    }
    assert named_otherwise == AMERICAN
    # only the names differ, and nothing else of the list
    assert {unit.printed[0]: (unit.singular, unit.plural) for unit in british.units} | {
        printed: names for printed, names in AMERICAN.items()
    } == {unit.printed[0]: (unit.singular, unit.plural) for unit in american.units}
    assert (american.words, american.labels, american.magnitudes) == (
        british.words,
        british.labels,
        british.magnitudes,
    )


@pytest.mark.parametrize(
    "tag", ["en-GB", "en-CA", "en-AU", "en-IE", "en-IN", "en-Latn", "en-x-us", "EN-gb"]
)
def test_every_other_english_tag_names_its_units_the_british_way(tag: str) -> None:
    """D-238 stays for every tag but en-US: the document's tag alone decides (#114)."""
    assert units(tag) == units("en")


@pytest.mark.parametrize(
    ("tag", "region"),
    [
        ("en", ""),
        ("en-US", "US"),
        ("en-us", "US"),
        ("en-Latn-US", "US"),
        ("en-Latn", ""),
        ("es-419", "419"),
        ("zh-yue-HK", "HK"),
        ("de-1996", ""),
        ("en-x-us", ""),
        ("en-GB-oxendict", "GB"),
    ],
)
def test_the_region_is_read_off_the_bcp_47_tag(tag: str, region: str) -> None:
    assert region_of(tag) == region


@pytest.mark.parametrize("printed", list(AMERICAN))
@pytest.mark.parametrize("tag", ["en-US", "en-GB", "en"])
def test_each_unit_named_otherwise_reads_the_same_on_a_second_run(printed: str, tag: str) -> None:
    """Singular and plural, read under each tag, and again over the first run's words."""
    singular, plural = AMERICAN[printed]
    if tag != "en-US":
        unit = next(unit for unit in units("en").units if unit.printed[0] == printed)
        singular, plural = unit.singular, unit.plural
    context = StepContext(tag)
    document = make_document([(BlockKind.PARAGRAPH, f"It was 1 {printed}, then 5 {printed}.")], tag)
    first = spoken_text(run_steps(document, context, strict=True).script())
    again = make_document([(BlockKind.PARAGRAPH, first)], tag)
    assert first == f"It was 1 {singular}, then 5 {plural}."
    assert spoken_text(run_steps(again, context, strict=True).script()) == first


def test_the_readings_of_en_us_and_en_gb_never_mix() -> None:
    """The units readings are kept by the whole tag, so a job of one region never hears
    another's names, whichever asked first (#114)."""
    text = "a 5 km race"
    gb = readings.readings_of("units", text, "en-GB")
    us = readings.readings_of("units", text, "en-US")
    assert [found.words for found in gb] == ["kilometre"]
    assert [found.words for found in us] == ["kilometer"]
    assert [found.words for found in readings.readings_of("units", text, "en-GB")] == ["kilometre"]
    assert readings.words_of("units", "en-US").measures != readings.words_of("units", "en").measures
    assert "square meters" in readings.words_of("units", "en-US").measures
    assert "square metres" in readings.words_of("units", "en-GB").measures


def test_no_unit_form_is_also_a_magnitude_letter_except_the_spaced_kelvin() -> None:
    table = units("en")
    assert table is not None
    forms = {form for unit in table.units for form in unit.printed}
    assert forms & set(table.magnitudes) == {"K"}  # spaced: kelvin; glued: thousand (D-241)


GOOD_ABBREVIATION = (
    '[[abbreviation]]\nprinted = ["e.g."]\nreads = "for example"\nbefore = "anything"\n'
)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[[abbreviation]\n", "abbr.toml: "),
        (GOOD_ABBREVIATION.replace('reads = "for example"\n', ""), "reads must be words"),
        (GOOD_ABBREVIATION + "colour = 1\n", "unknown keys"),
        (GOOD_ABBREVIATION + GOOD_ABBREVIATION, "'e.g.' is listed twice"),
        (GOOD_ABBREVIATION.replace("anything", "always"), "before must be one of"),
        (GOOD_ABBREVIATION.replace('"e.g."', '"eg"'), "ends in a full stop"),
        (GOOD_ABBREVIATION.replace('["e.g."]', "[]"), "printed must be a list"),
        (GOOD_ABBREVIATION + "can_end_sentence = 1\n", "true or false"),
        (GOOD_ABBREVIATION + "exact_case = 1\n", "true or false"),
        (GOOD_ABBREVIATION + 'before_year = ""\n', "before_year must be words"),
        (
            GOOD_ABBREVIATION + "exact_case = true\n" + GOOD_ABBREVIATION + "exact_case = true\n",
            "'e.g.' is listed twice",
        ),
        (
            GOOD_ABBREVIATION + GOOD_ABBREVIATION.replace("e.g.", "E.G.") + "exact_case = true\n",
            "'E.G.' is also listed in any case",
        ),
    ],
)
def test_a_broken_abbreviation_list_names_the_file_and_entry(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message) as raised:
        parse_abbreviations("abbr.toml", text)
    assert str(raised.value).startswith("abbr.toml")


WORDS = (
    '[words]\nper = "per"\nsquare = "square"\ncubic = "cubic"\nsquared = "squared"\n'
    'cubed = "cubed"\napproximately = "approximately"\nabout = "about"\ntimes = "times"\n'
    'labels = ["figure"]\narticles = ["a"]\n'
)
GOOD_UNIT = '[[unit]]\nprinted = ["m"]\nsingular = "metre"\nplural = "metres"\n'
US_NAMES = 'region.US = { singular = "meter", plural = "meters" }\n'


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (GOOD_UNIT, "a \\[words\\] table is needed"),
        (WORDS.replace('times = "times"\n', "") + GOOD_UNIT, "times must be words"),
        (WORDS + GOOD_UNIT + GOOD_UNIT, "'m' is listed twice"),
        (WORDS + GOOD_UNIT.replace("plural", "plurals"), "unknown keys"),
        (WORDS + GOOD_UNIT + "length = 2\n", "true or false"),
        (WORDS + '[[magnitude]]\nprinted = ["K"]\nreads = "thousand"\n' * 2, "listed twice"),
        (WORDS + GOOD_UNIT.replace('["m"]', '[" m"]'), "printed must be a list"),
        (WORDS + 'decimal = ";"\n' + GOOD_UNIT, "decimal must be"),
        (WORDS + GOOD_UNIT + 'gender = "x"\n', "gender must be one of"),
        (WORDS + 'dative = ["mit"]\n' + GOOD_UNIT, "need a \\[words.one\\] table"),
        (
            WORDS + "[words.one]\ndative = { m = 'a', f = 'b', n = 'c' }\n" + GOOD_UNIT,
            "the nominative is needed",
        ),
        (
            WORDS + "[words.one]\nnominative = { m = 'a', f = 'b' }\n" + GOOD_UNIT,
            "give exactly the genders",
        ),
        (
            WORDS + "[words.one]\nnominative = { m = 'a', f = 'b', n = 'c' }\n" + GOOD_UNIT,
            "every unit needs a gender",
        ),
        (
            WORDS + "[words.one]\ngenitive = { m = 'a', f = 'b', n = 'c' }\n" + GOOD_UNIT,
            "unknown keys",
        ),
        (WORDS + "one = 3\n" + GOOD_UNIT, "one must be a table"),
        (WORDS + GOOD_UNIT + "region = 3\n", "region must be a table"),
        (WORDS + GOOD_UNIT + US_NAMES.replace("US", "us"), "region subtag in upper case"),
        (WORDS + GOOD_UNIT + US_NAMES.replace("US", "USA"), "region subtag in upper case"),
        (WORDS + GOOD_UNIT + 'region.US = { singular = "meter" }\n', "exactly singular and"),
        (WORDS + GOOD_UNIT + US_NAMES.replace('"meters"', '""'), "plural must be words"),
    ],
)
def test_a_broken_unit_list_names_the_file_and_entry(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_units("units.toml", text)


def test_a_good_unit_list_parses() -> None:
    table = parse_units("units.toml", WORDS + GOOD_UNIT)
    assert table.units[0].plural == "metres"
    assert table.labels == {"figure"}
    assert (table.decimal, table.joined_powers, table.hyphen_singular) == (".", False, True)


def test_a_unit_takes_the_names_its_region_table_gives_for_the_region_read() -> None:
    text = WORDS + GOOD_UNIT + US_NAMES
    assert parse_units("units.toml", text).units[0].plural == "metres"
    assert parse_units("units.toml", text, region="GB").units[0].plural == "metres"
    american = parse_units("units.toml", text, region="US").units[0]
    assert (american.singular, american.plural) == ("meter", "meters")


def test_articles_may_be_left_out_and_german_keys_parse() -> None:
    words = WORDS.replace('articles = ["a"]\n', "") + (
        'decimal = ","\njoined_powers = true\nhyphen_singular = false\n'
        'dative = ["Mit"]\naccusative = ["für"]\nlabel_joins = ["Bzw."]\n'
        "[words.one]\nnominative = { m = 'ein', f = 'eine', n = 'ein' }\n"
    )
    table = parse_units("units.toml", words + GOOD_UNIT + 'gender = "m"\n')
    assert table.articles == frozenset()
    assert (table.decimal, table.joined_powers, table.hyphen_singular) == (",", True, False)
    assert table.ones == {"nominative": {"m": "ein", "f": "eine", "n": "ein"}}
    assert (table.dative, table.accusative) == ({"mit"}, {"für"})
    assert table.label_joins == ("bzw.",)
    assert table.units[0].gender == "m"


# ---- abbreviations ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # anywhere (D-230)
        ("included, i.e., preschoolers", "included, that is, preschoolers"),
        ("E.g., the first", "For example, the first"),
        ("see i. e. this", "see that is this"),
        ("cf. the second, viz. the large one", "compare the second, namely the large one"),
        (
            "w.r.t. the weights, s.t. it falls; w.l.o.g. n is even",
            "with respect to the weights, such that it falls; without loss of generality n is even",
        ),
        (
            "Approx. half; approx. 30; esp. here; incl. two; avg. score",
            "Approximately half; approximately 30; especially here; including two; average score",
        ),
        ("Prof. Lee spoke", "Professor Lee spoke"),
        # before a number, a label or a word only
        ("built ca. 1900 or ca.1900", "built circa 1900 or circa 1900"),
        ("ca. that time", "ca. that time"),
        ("Nos. 4 and 5", "Numbers 4 and 5"),
        (
            "in Eq. (8), eq.(1), Eq. [3], Eq.[4], Eqs. 2 and 3, Eqn. 4",
            "in Equation (8), equation (1), Equation [3], Equation [4], Equations 2 and 3, "
            "Equation 4",
        ),
        (
            "Fig. 2a, Fig.4, Figs. 3, FIG. 3, fig. 2",
            "Figure 2a, Figure 4, Figures 3, Figure 3, figure 2",
        ),
        (
            "Sec. III, Sect. 2, Secs. 2, App. B, App.B",
            "Section III, Section 2, Sections 2, Appendix B, Appendix B",
        ),
        (
            "Alg. 1, Thm. 2, Def. 3, Prop. 4, Cor. 5, Lem. 6, Ch. 7, Chap. 8",
            "Algorithm 1, Theorem 2, Definition 3, Proposition 4, Corollary 5, Lemma 6, "
            "Chapter 7, Chapter 8",
        ),
        (
            "Tab. 2, Tabs. 3, Ref. 4, Refs. 5, Ex. 6, Exp. 7, Algs. 8",
            "Table 2, Tables 3, Reference 4, References 5, Example 6, Experiment 7, Algorithms 8",
        ),
        ("Suppl. Fig. 3 and Suppl. Material", "Supplementary Figure 3 and Supplementary Material"),
        (
            "the Tab. key, the Sec. The end, Suppl. here",
            "the Tab. key, the Sec. The end, Suppl. here",
        ),
        # left as printed (D-231 to D-233)
        (
            "Dr. Kim et al. compared No. 5 vs. No. 6, etc.",
            "Dr. Kim et al. compared No. 5 vs. No. 6, etc.",
        ),
        # read since #3029, which replaces D-233 for them
        ("see p. 8 and pp. 3-5, vol. 2", "see page 8 and pages 3-5, volume 2"),
        # not part of a longer word or dotted chain
        ("Piantadosi, S.T., and I.E. Smith", "Piantadosi, S.T., and I.E. Smith"),
        ("the gifs. and e.g.x and preFig. 2", "the gifs. and e.g.x and preFig. 2"),
    ],
)
def test_abbreviations_read(text: str, expected: str) -> None:
    assert said(ABBREVIATIONS, text) == expected


@pytest.mark.parametrize("language", ["en", "de"])
def test_a_listed_form_with_an_i_of_another_alphabet_never_fails_the_step(language: str) -> None:
    """The pattern ignores case, so it also finds "\u0131.e." and "\u0130.E." (#2932)."""
    listed = abbreviations(language)
    assert listed is not None
    forms = [form for entry in listed for form in entry.printed if "i" in form.lower()]
    assert forms
    for letter in "\u0131\u0130":
        for form in forms:
            printed = form.replace("i", letter).replace("I", letter)
            document = make_document([(BlockKind.PARAGRAPH, f"So 5 {printed} 12, {printed} da.")])
            check_edits(document, ABBREVIATIONS.find(document, StepContext(language)))


@pytest.mark.parametrize("text", ["This is \u0131.e. fine.", "This is i.e. fine."])
def test_a_dotless_i_reads_as_the_listed_form(text: str) -> None:
    assert said(ABBREVIATIONS, text) == "This is that is fine."


def test_an_abbreviation_edit_names_the_printed_form_and_its_reading() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "Children, e.g., toddlers (Fig. 1).")])
    edits = ABBREVIATIONS.find(document, EN)
    assert [(e.span, e.kind, e.replacement, e.reason) for e in edits] == [
        (Span(0, 10, 14), EditKind.REPLACE, "for example",
         'abbreviation "e.g." read as "for example"'),
        (Span(0, 26, 30), EditKind.REPLACE, "Figure", 'abbreviation "Fig." read as "Figure"'),
    ]  # fmt: skip
    assert {e.step for e in edits} == {"abbreviations"}


@pytest.mark.parametrize(
    ("text", "expected", "end"),
    [
        ("scored 3 and 4, resp. The next", "scored 3 and 4, respectively. The next", 20),
        ("scored 3 and 4, resp.", "scored 3 and 4, respectively.", 20),
        (
            "scored 3 and 4, resp. \u201cThe next",
            "scored 3 and 4, respectively. \u201cThe next",
            20,
        ),
        ("scored 3 and 4, resp. the next", "scored 3 and 4, respectively the next", 21),
        ("as in e.g. BERT", "as in for example BERT", 10),
    ],
)
def test_a_sentence_end_keeps_its_full_stop(text: str, expected: str, end: int) -> None:
    """D-234: only abbreviations that can end a sentence leave their full stop there."""
    assert said(ABBREVIATIONS, text) == expected
    (edit,) = ABBREVIATIONS.find(make_document([(BlockKind.PARAGRAPH, text)]), EN)
    assert edit.span.end == end


def test_the_cutter_still_ends_the_sentence_after_a_kept_full_stop() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "A and B, resp. The next one.")])
    from sci2audio.textprep import cut_utterances

    run = run_steps(document, EN, steps=(ABBREVIATIONS,), strict=True)
    cut = [u.text for u in cut_utterances(document, run.script())]
    assert cut == ["A and B, respectively.", "The next one."]


def test_white_space_inside_and_after_an_abbreviation() -> None:
    assert said(ABBREVIATIONS, "toddlers, e.\u00a0g., in") == "toddlers, for example, in"
    assert said(ABBREVIATIONS, "see Fig.\n2 and i.e.\nthis") == "see Figure 2 and that is this"
    assert said(ABBREVIATIONS, "see Fig.\u00a02") == "see Figure 2"


@pytest.mark.parametrize("kind", [BlockKind.FURNITURE, BlockKind.TABLE, BlockKind.FORMULA,
                                  BlockKind.FIGURE])  # fmt: skip
def test_furniture_and_placeholders_are_left_to_their_own_steps(kind: BlockKind) -> None:
    document = make_document([(kind, "e.g. 5 mg/kg at 37 \u00b0C, Fig. 2")])
    assert ABBREVIATIONS.find(document, EN) == []
    assert UNITS.find(document, EN) == []


@pytest.mark.parametrize("kind", [BlockKind.HEADING, BlockKind.CAPTION, BlockKind.LIST_ITEM,
                                  BlockKind.FOOTNOTE])  # fmt: skip
def test_every_other_kind_is_read(kind: BlockKind) -> None:
    assert said(ABBREVIATIONS, "Proof of Lem. 1", kind) == "Proof of Lemma 1"
    assert said(UNITS, "It took 5 mg", kind) == "It took 5 milligrams"


def test_the_steps_declare_their_categories_and_stage() -> None:
    assert (UNITS.id, UNITS.category, UNITS.stage) == (
        "units", Category.NUMBERS_AND_UNITS, Stage.INLINE)  # fmt: skip
    assert (ABBREVIATIONS.id, ABBREVIATIONS.category, ABBREVIATIONS.stage) == (
        "abbreviations", Category.ABBREVIATIONS, Stage.INLINE)  # fmt: skip
    assert UNITS.languages == ABBREVIATIONS.languages == ("en", "de")
    french = make_document([(BlockKind.PARAGRAPH, "p.ex. 5 mg, e.g.")], language="fr")
    assert run_steps(french, StepContext("fr"), strict=True).outcomes == ()


# ---- units --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # TP-10's examples
        (
            "Doses of 3.5 mg/kg at 37 \u00b0C",
            "Doses of 3.5 milligrams per kilogram at 37 degrees Celsius",
        ),
        ("1 m and 5 km/h", "1 metre and 5 kilometres per hour"),
        # plural agreement (D-237)
        (
            "1 m, 1.0 m, 0.5 m, 2 m, 1,000 m",
            "1 metre, 1.0 metres, 0.5 metres, 2 metres, 1,000 metres",
        ),
        (
            "1\u20132 h, 0\u20131 h, 5-10 mg, \u22121 \u00b0C",
            "1\u20132 hours, 0\u20131 hours, 5-10 milligrams, \u22121 degree Celsius",
        ),
        (
            "a 5-km race, a 10-mg dose, a 1 m pole, an 8 h day",
            "a 5-kilometre race, a 10-milligram dose, a 1 metre pole, an 8 hour day",
        ),
        # per, negative exponents and powers (D-239)
        (
            "2 m s\u207b\u00b9, 3 m s^-1, 4 m s-1, 5 km h\u207b\u00b9",
            "2 metres per second, 3 metres per second, 4 metres per second, 5 kilometres per hour",
        ),
        (
            "2 mg kg\u207b\u00b9 day\u207b\u00b9 and 5 mg/kg/day",
            "2 milligrams per kilogram per day and 5 milligrams per kilogram per day",
        ),
        (
            "3 J/(kg\u00b7K) and 2 W/(m\u00b2\u00b7K)",
            "3 joules per kilogram per kelvin and 2 watts per square metre per kelvin",
        ),
        (
            "5 m\u00b2, 3 m^2, 4 cm\u00b3, 5 m2, 3 W m\u207b\u00b2, 6 kg/m\u00b3",
            "5 square metres, 3 square metres, 4 cubic centimetres, 5 square metres, "
            "3 watts per square metre, 6 kilograms per cubic metre",
        ),
        (
            "9.8 m/s\u00b2, 9.8 m/s2, 2 s\u00b2",
            "9.8 metres per second squared, 9.8 metres per second squared, 2 seconds squared",
        ),
        (
            "3 m/s\u00b3 and 2 s\u00b3",  # not a length: "cubed" (mutation run, #80)
            "3 metres per second cubed and 2 seconds cubed",
        ),
        ("5 s\u207b\u00b9", "5 per second"),
        (
            "5 N m, 2 kW h, 3 kW\u00b7h, 4 N\u22c5m",
            "5 newton metres, 2 kilowatt hours, 3 kilowatt hours, 4 newton metres",
        ),
        # degrees and kelvin (D-240)
        (
            "37\u00b0C, 37 \u02daC, 37 \u2103, 37 \u00baC, 98 \u00b0F, 98 \u2109",
            "37 degrees Celsius, 37 degrees Celsius, 37 degrees Celsius, 37 degrees Celsius, "
            "98 degrees Fahrenheit, 98 degrees Fahrenheit",
        ),
        (
            "45\u00b0, 45 \u00b0, 1\u00b0, 300 K, 1 K",
            "45 degrees, 45 degrees, 1 degree, 300 kelvin, 1 kelvin",
        ),
        # glued and spaced (D-236)
        (
            "9kg, 0.1ps, 25meV, 12 GB, 5\u00a0mg, 5\u2009mg, 5\u202fmg, 5\nmg",
            "9 kilograms, 0.1 picoseconds, 25 millielectronvolts, 12 gigabytes, 5 milligrams, "
            "5 milligrams, 5 milligrams, 5 milligrams",
        ),
        (
            "1.42\u02daA, 5 \u00c5, 5 \u212b, 3.6eV\u02daA",
            "1.42 angstroms, 5 angstroms, 5 angstroms, 3.6 electronvolt angstroms",
        ),
        (
            "5 \u00b5m, 2 \u03bcm, 3 \u00b5L, 4 \u03a9, 5 k\u2126",
            "5 micrometres, 2 micrometres, 3 microlitres, 4 ohms, 5 kilohms",
        ),
        ("10\u2078 m/s and 3 \u00d7 10^8 m", "10\u2078 metres per second and 3 times 10^8 metres"),
        # magnitudes (D-241)
        (
            "441K apps, 332M words, 100k steps, 175B tokens, 2bn people, 1.5k items",
            "441 thousand apps, 332 million words, 100 thousand steps, 175 billion tokens, "
            "2 billion people, 1.5 thousand items",
        ),
        ("trained on 15M", "trained on 15 million"),  # at the end of the block
        ("441K", "441 thousand"),
        ("300K.", "300 thousand."),
        # left as printed
        (
            "the 1990s, 2D maps, 5G, 5m, 5s, 2a, 3 in, at 5 pm, 12%, 12 %",
            "the 1990s, 2D maps, 5G, 5m, 5s, 2a, 3 in, at 5 pm, 12%, 12 %",
        ),
        (
            "Figure 2 A, Table 3 C, Fig. 2 h, step 4 s, group 5 m",
            "Figure 2 A, Table 3 C, Fig. 2 h, step 4 s, group 5 m",
        ),
        (
            "COVID-19 m, GPT-3 h, x2 m, B12 g, 10:30 h, 1/2 h, 0,5 mg",
            "COVID-19 m, GPT-3 h, x2 m, B12 g, 10:30 h, 1/2 h, 0,5 mg",
        ),
        ("1 A note, 5 A current, 5 A.", "1 A note, 5 A current, 5 amperes."),
        # a number inside a power is no number of its own
        ("5\u00b0^-1B, 5 s^{-1}B, 5 s^{2}K", "5\u00b0^-1B, 5 s^{-1}B, 5 s^{2}K"),
        ("5 m A and 10 V A", "5 metres A and 10 volts A"),
        ("5 day course and 2 weeks", "5 day course and 2 weeks"),
        ("5 mgs and 5 mg2 and 5 m3x", "5 mgs and 5 mg2 and 5 m3x"),
        ("5 K/s glued 5K/s", "5 kelvin per second glued 5K/s"),
        # a label word carries over a list of labels; a plural label word is a label word too
        (
            "Figures 2B and 3B, Figs. 2A and 3B, panels 2A and 4B, Tables 1A, 1B, and 2C",
            "Figures 2B and 3B, Figs. 2A and 3B, panels 2A and 4B, Tables 1A, 1B, and 2C",
        ),
        (
            "Types 1A or 2B, Figure 1, panels A and 3B, Fig. 3B\u2013D and 4B, Figures 2 and 3 A",
            "Types 1A or 2B, Figure 1, panels A and 3B, Fig. 3B\u2013D and 4B, Figures 2 and 3 A",
        ),
        (
            "Our 7B model, the 175B model, trained 7B and 13B models, between 2 and 3 B",
            "Our 7 billion model, the 175 billion model, trained 7 billion and 13 billion models, "
            "between 2 and 3 B",
        ),
    ],
)
def test_units_read(text: str, expected: str) -> None:
    assert said(UNITS, text) == expected


def test_a_unit_edit_names_the_printed_unit_and_its_reading() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "Doses of 3.5 mg/kg and 9kg.")])
    edits = UNITS.find(document, EN)
    assert [(e.span, e.kind, e.replacement, e.reason) for e in edits] == [
        (Span(0, 13, 18), EditKind.REPLACE, "milligrams per kilogram",
         '"mg/kg" read as "milligrams per kilogram"'),
        (Span(0, 24, 26), EditKind.REPLACE, " kilograms", '"kg" read as "kilograms"'),
    ]  # fmt: skip


# ---- symbols ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "\u2248 95% and x \u2248 3 and x\u22483",
            "approximately 95% and x approximately 3 and x approximately 3",
        ),
        (
            "~5 runs, ~ 10, (~5), \u223c 0.1, ~-3, ~.5",
            "about 5 runs, about 10, (about 5), about 0.1, about -3, about .5",
        ),
        ("X ~ N(0, 1), 5~10, 5 ~ 10, ~/data", "X ~ N(0, 1), 5~10, 5 ~ 10, ~/data"),
        # after a unit and its power, "~" is "about"
        ("5 \u00c5\u00b3~5, 5 \u00c53~5", "5 cubic angstroms about 5, 5 cubic angstroms about 5"),
        (
            "3 \u00d7 4, d \u00d7 d, 2\u00d7 faster, \u00d710, a\u00d7b",
            "3 times 4, d times d, 2 times faster, times 10, a times b",
        ),
        ("\u00d7\u00d7 and \u2248\u2248", "\u00d7\u00d7 and \u2248\u2248"),
        (
            "3 x 4, 3x4, 1920x1080, 10x speedup, 3.5x., 2x3x4",
            "3 times 4, 3 times 4, 1920 by 1080, 10 times speedup, 3.5 times., 2 times 3 times 4",
        ),
        (
            "0x1F, x86, 2 x n, 2xl, 0003-066X, 10.1/2x3",
            "0x1F, x86, 2 x n, 2xl, 0003-066X, 10.1/2x3",
        ),
        # in a formula the x is the variable: an operator before the number or after the x
        (
            "y = 2x + 1, the term 3x^2, f(x) = 4x., 2x(1+y), 5x/2, 1 - 3x, x<2x",
            "y = 2x + 1, the term 3x^2, f(x) = 4x., 2x(1+y), 5x/2, 1 - 3x, x<2x",
        ),
        (
            "a speedup (10x), 10x, and 4x faster",
            "a speedup (10 times), 10 times, and 4 times faster",
        ),
        ("\u00d75x and times 5x", "times 5x and times 5x"),  # "\u00d7" and its reading: operators
        ("35 \u2030 and 35\u2030", "35 per mille and 35 per mille"),
        (
            "\u00b5 = 3, \u00b5B, 5 \u00b5m, \u03bc = 2",
            "\u03bc = 3, \u03bcB, 5 micrometres, \u03bc = 2",
        ),
    ],
)
def test_symbols_read(text: str, expected: str) -> None:
    assert said(UNITS, text) == expected


def test_a_symbol_edit_names_the_symbol() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "x \u2248 3, ~5, \u00b5B")])
    reasons = [e.reason for e in UNITS.find(document, EN)]
    assert reasons == [
        '"\u2248" read as "approximately"',
        '"~" read as "about"',
        'micro sign "\u00b5" read as the Greek letter "\u03bc"',
    ]


# ---- properties ---------------------------------------------------------------------------

_TOKENS = [
    "5", "1", "1.0", "0.5", "1,000", "10\u2078", "3", "-", "\u2212", "\u2013", " ", " ", " ",
    "\u00a0", "\n", "m", "mg", "kg", "km", "h", "s", "K", "A", "M", "k", "B", "\u00b0", "\u00b0C",
    "\u02daA", "\u00c5", "eV", "\u00b5m", "\u00b5", "\u03bc", "/", "/(", ")", "\u00b7", "\u00b2",
    "\u00b3", "\u207b\u00b9", "^2", "^-1", "2", "x", "X", "\u00d7", "\u2248", "~", "\u223c",
    "\u2030", "%", "e.g.", "i.e.", "E.g.", "i. e.", "Fig.", "fig.", "FIG.", "Eq.", "eq.", "(",
    "(1)", "App.", "B", "III", "resp.", "approx.", "ca.", "Suppl.", "The", "the", "a", "Figure",
    "note", ".", ",", "S.T.", "x86", "0x1F", "day", "Prof.",
]  # fmt: skip
_TEXTS = st.lists(st.sampled_from(_TOKENS), min_size=1, max_size=30).map("".join)


@st.composite
def unit_documents(draw: st.DrawFn) -> Document:
    """Paragraphs that always hold a unit and an abbreviation the steps read, plus random
    tokens around them, so every example exercises both steps (#83 density lesson)."""
    blocks = []
    for _ in range(draw(st.integers(1, 3))):
        text = draw(_TEXTS) + " 5 mg/kg, e.g. " + draw(_TEXTS)
        kind = draw(st.sampled_from([BlockKind.PARAGRAPH, BlockKind.FOOTNOTE, BlockKind.TABLE]))
        blocks.append(Block(kind, text))
    return make_document(blocks)


@given(unit_documents())
def test_both_steps_keep_the_contract_on_any_document(document: Document) -> None:
    """Spans valid, no overlap, the same edits each time, idempotent, no ask (conformance)."""
    for step in (UNITS, ABBREVIATIONS):
        check_text_step(step, [document], allow_ask=False)


def _digits(text: str) -> str:
    return "".join(char for char in text if char in "0123456789")


@given(unit_documents())
@example(make_document([(BlockKind.PARAGRAPH, "5 5 mg/kg, e.g. 5mg^25")]))  # #2967
@example(make_document([(BlockKind.PARAGRAPH, "5°^25")]))  # #2860
@example(make_document([(BlockKind.PARAGRAPH, "5 mg/kg, e.g. 5^21,000 x**3 10**6")]))  # #3047
@example(make_document([(BlockKind.PARAGRAPH, "Per 100 g: 389 kcal/1628 kJ")]))  # #2979
@example(make_document([(BlockKind.PARAGRAPH, "A⁻¹x of ∑ᵢ₌₁ⁿ ‖x‖₂")]))  # #3051
@example(make_document([(BlockKind.PARAGRAPH, "5 5 mg/kg, e.g. 5/mg⁻¹")]))  # #3101
def test_no_step_adds_or_moves_a_digit(document: Document) -> None:
    """Replacements hold no digit but those of a power above 3, which `units` reads with its
    number ("to the power of 25", #2176); `units` removes only the digits of a unit's power,
    and `abbreviations` never touches one."""
    for edit in ABBREVIATIONS.find(document, EN) + UNITS.find(document, EN):
        removed = document.blocks[edit.span.block].text[edit.span.start : edit.span.end]
        if edit.step == "abbreviations":
            assert not _digits(removed) + _digits(edit.replacement), edit
        else:
            # a raised one too: "/mg⁻¹" holds the "1" of its words (#3101)
            printed = _digits(unicodedata.normalize("NFKC", removed))
            assert _digits(edit.replacement) in ("", printed), edit
            assert removed[:1] not in "0123456789", edit  # never the number itself


@pytest.mark.deep
def test_random_token_soup_never_gives_overlapping_or_bad_edits() -> None:
    """A fixed-seed fuzz through `core.check_edits` (the check that found #103's overlaps);
    30,000 texts in the nightly run."""
    rng = random.Random(68)  # noqa: S311 (a fixed seed for a repeatable fuzz, not secrecy)
    count = 30_000 if os.environ.get("HYPOTHESIS_PROFILE") == "nightly" else 2_000
    for _ in range(count):
        text = "".join(rng.choice(_TOKENS) for _ in range(rng.randint(1, 25)))
        document = make_document([(BlockKind.PARAGRAPH, text)])
        for step in (UNITS, ABBREVIATIONS):
            check_edits(document, step.find(document, EN))


@pytest.mark.timeout(60)
def test_a_very_long_block_takes_no_more_than_linear_time() -> None:
    """100,000 characters of units and abbreviations: no per-match look-back (#103 lesson)."""
    unit = "It took 5 mg/kg, e.g. at 37 \u00b0C, ~5 runs, 3 x 4 grids and Fig. 2; "

    def run(text: str) -> list[Edit]:
        document = make_document([(BlockKind.PARAGRAPH, text)])
        return UNITS.find(document, EN) + ABBREVIATIONS.find(document, EN)

    # 8 times the text against a base run (#276)
    edits = assert_linear(run, lambda n: (unit * 1600)[:n], 100_000)
    assert len(edits) > 9_000


# ---- second runs (#159, #160) -------------------------------------------------------------


def _both_runs(text: str) -> tuple[str, str]:
    document = make_document([(BlockKind.PARAGRAPH, text)])
    first = spoken_text(run_steps(document, EN, strict=True).script())
    again = make_document([(BlockKind.PARAGRAPH, first)])
    return first, spoken_text(run_steps(again, EN, strict=True).script())


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [  # #159: a soft hyphen or zero-width space does not hide a unit or an abbreviation
        ("0\u00adK", "0 thousand"),
        ("5\u00adkg", "5 kilograms"),
        ("5 \u200bmg", "5 milligrams"),
        ("e.\u00adg. this", "for example this"),
        ("Fig\u200b. 3 shows", "Figure 3 shows"),
        # #160: once "x" reads "times", the number after it is found on the first run too
        ("5 5 mg/kg, e.g. 5 x86K", "5 5 milligrams per kilogram, for example 5 times 86 thousand"),
        ("5 x86K", "5 times 86 thousand"),
        # #253: a power before the x, which the numbers step reads in the same run
        ("10⁶ x1", "10 to the power of 6 times 1"),
        ("a 10⁶ x 3 grid", "a 10 to the power of 6 times 3 grid"),
        ("10⁸ x86K", "10 to the power of 8 times 86 thousand"),  # nightly seed 8006
        # ... and "<" before a CI read glued, as the statistics step leaves it
        ("<CI=", "<confidence interval ="),
        # ... and an x before the times sign, which reads "times" after it as before it
        ("5x\u00d7 3", "5x times 3"),
        ("a 5x times", "a 5x times"),
        # ... and an abbreviation before a link the links step removes
        ("See Fig. https://x.org/a 3.", "See Figure 3."),
        ("See Fig. <https://x.org/a> 3.", "See Figure 3."),
        ("See Fig. (see https://x.org/a) 3.", "See Figure 3."),
        ("See Fig.          https://x.org/a 3.", "See Figure 3."),
        # ... and a label after a symbol and a full stop (nightly seed 6007)
        ("\u00d7.Figure 5 mg/kg", "times.Figure 5 mg/kg"),
    ],
)
def test_units_and_abbreviations_read_the_same_on_the_first_and_second_run(
    printed: str, spoken: str
) -> None:
    assert _both_runs(printed) == (spoken, spoken)


def test_an_edit_behind_an_unread_character_is_mapped_onto_the_printed_text() -> None:
    """#159: the edit's span is mapped back onto the printed text: the unit itself, after
    the soft hyphen, which the Unicode step leaves out."""
    document = make_document([(BlockKind.PARAGRAPH, "5\u00adkg and 5k\u200bg")])
    edits = UNITS.find(document, EN)
    assert [(e.span.start, e.span.end, e.replacement) for e in edits] == [
        (2, 4, " kilograms"),
        (10, 13, " kilograms"),  # an unread character inside the unit is taken in
    ]
    assert all("\u00ad" not in e.reason and "\u200b" not in e.reason for e in edits)


def test_a_magnitude_after_a_raised_mass_number_is_no_thousand() -> None:
    """#449: a run of one to three digits set small and raised before "K" (here sized and
    placed as in a PDF, no tag) is a mass number; the digits become superscript digits and
    the "K" stays. Plain, too long or not raised: "thousand" as before."""
    runs = [
        ("We use ", 10.0, 100.0),
        ("40", 7.0, 97.0),  # small and raised: a mass number
        ("K, ", 10.0, 100.0),
        ("40", 10.0, 100.0),  # the text's size: plain
        ("K, ", 10.0, 100.0),
        ("40", 7.0, 103.0),  # small but on the line: no mass number
        ("K, ", 10.0, 100.0),
        ("40", 10.0, 97.0),  # raised but in the text's size: no mass number
        ("K, ", 10.0, 100.0),
        ("238", 7.0, 97.0),  # three digits: a mass number
        ("K, ", 10.0, 100.0),
        ("40", 7.0, 97.0),  # raised before a glued unit: the unit is read as before
        ("kg and ", 10.0, 100.0),
        ("1234", 7.0, 97.0),  # four digits: no mass number
        ("K.", 10.0, 100.0),
    ]
    line, x = [], 0.0
    for text, size, top in runs:
        line.append(TextRun(text, size=size, box=Box(x, top, x + 5 * len(text), top + size)))
        x += 5 * len(text)
    text = "".join(run.text for run in line)
    page = Page(1, (TextLine("l0", tuple(line)),))
    block = Block(BlockKind.PARAGRAPH, text, (Part("l0", 0),))
    document = Document(Content(Source("a.pdf", SourceFormat.PDF), (page,)), "en", (block,))
    run = run_steps(document, EN, steps=(UNITS,), strict=True)
    assert spoken_text(run.script()) == (
        "We use ⁴⁰K, 40 thousand, 40 thousand, 40 thousand, ²³⁸K, 40 kilograms and 1234 thousand."
    )
    (raised,) = [e for e in run.accepted if e.span.start == 7]
    assert (raised.span.end, raised.kind) == (9, EditKind.REPLACE)
    assert raised.reason == 'raised "40" before "K" kept as printed, not "thousand"'


@pytest.mark.parametrize("letter", ["K", "k", "M", "B", "bn"])
def test_a_raised_mass_number_keeps_every_magnitude_letter(letter: str) -> None:
    document = make_document(
        [(BlockKind.PARAGRAPH, f"We use 40{letter} now")], tags={0: [(7, 9, "sup")]}
    )
    assert spoken_text(run_steps(document, EN, steps=(UNITS,)).script()) == f"We use ⁴⁰{letter} now"


@pytest.mark.parametrize(
    ("text", "raised"),
    [
        ("At T = 104K the gas is hot.", (9, 10)),
        ("The x40K value.", (5, 7)),
        ("14K and more", (1, 2)),  # after a digit at the block's start
    ],
)
def test_a_raised_run_glued_after_a_letter_or_digit_is_no_mass_number(
    text: str, raised: tuple[int, int]
) -> None:
    """An exponent ("10⁴K") is no mass number: no superscript edit, the same on both runs."""
    document = make_document([(BlockKind.PARAGRAPH, text)], tags={0: [(*raised, "sup")]})
    found = UnitStep().find(document, EN)
    assert not [e for e in found if e.reason.startswith('raised "')]
    first, second = read_twice(Case("glued", 0, 576, "an exponent", document, ()))
    assert first == second


def test_a_raised_mass_number_at_the_block_start_is_a_mass_number() -> None:
    """Nothing stands before it, whatever the block ends with ("⁴⁰K in rocks 5")."""
    document = make_document(
        [(BlockKind.HEADING, "40K in rocks 5"), (BlockKind.PARAGRAPH, "Text.")],
        tags={0: [(0, 2, "sup")]},
    )
    found = UnitStep().find(document, EN)
    assert [e for e in found if e.reason.startswith('raised "40"')] != []
    first, second = read_twice(Case("start", 0, 572, "a block-start mass number", document, ()))
    assert first == second == ["⁴⁰K in rocks 5", "Text."]


def test_a_raised_number_before_a_unit_keeps_the_unit() -> None:
    """Only a magnitude changes: a raised number before a unit is read as before."""
    document = make_document([(BlockKind.PARAGRAPH, "We use 40 kg now")], tags={0: [(7, 9, "sup")]})
    assert (
        spoken_text(run_steps(document, EN, steps=(UNITS,)).script()) == "We use 40 kilograms now"
    )


# ---- German (#113, D-476, D-480) -----------------------------------------------------------

DE = StepContext("de")


def said_de(step: UnitStep | AbbreviationStep, text: str) -> str:
    document = make_document([(BlockKind.PARAGRAPH, text)], "de")
    return spoken_text(run_steps(document, DE, steps=(step,), strict=True).script())


def test_both_steps_handle_german() -> None:
    assert UNITS.handles("de")
    assert ABBREVIATIONS.handles("de-CH")
    assert not UNITS.handles("fr")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("z. B. hier", "zum Beispiel hier"),
        ("z.B. hier", "zum Beispiel hier"),
        ("Z. B. hier", "Zum Beispiel hier"),
        ("z.\u202fB. hier", "zum Beispiel hier"),  # a narrow no-break space, as typeset
        ("d. h. so", "das heißt so"),
        ("u. a. in Berlin", "unter anderem in Berlin"),
        ("Müller u. a. (2019)", "Müller und andere (2019)"),
        ("Müller u. a., 2019", "Müller und andere, 2019"),
        ("Müller u.a. 2019", "Müller und andere 2019"),
        ("bzw. so", "beziehungsweise so"),
        # #228: capitals with umlauts, "u. a." only after a name, "ff.", "o. ä."
        ("Dr. Özdemir", "Doktor Özdemir"),
        ("Hunde usw. Ältere Studien", "Hunde und so weiter. Ältere Studien"),
        ("Das gilt u. a. 2019", "Das gilt unter anderem 2019"),
        ("S. 12 ff.", "Seite 12 folgende."),
        ("S. 12 ff. und mehr", "Seite 12 folgende und mehr"),
        ("Hunde o. ä. sind", "Hunde oder Ähnliches sind"),
        ("Hunde u.ä. sind", "Hunde und Ähnliches sind"),
        ("max. 5, min. 3", "maximal 5, minimal 3"),
        ("Kinder u. Jugend", "Kinder und Jugend"),
        ("U. Müller", "U. Müller"),  # an initial: "u." is found only in lower case
        ("Ein- o. Ausgang", "Ein- o. Ausgang"),  # "oder", "oben" or "ohne": left as printed
        ("Haupt- resp. Nebeneffekte", "Haupt- respektive Nebeneffekte"),
        ("Lehr- vs. Lernzeit", "Lehr- versus Lernzeit"),
        ("ca. 5", "zirka 5"),
        ("vgl. Kap. 3", "vergleiche Kapitel 3"),
        ("Vgl. Abb. 2a", "Vergleiche Abbildung 2a"),
        ("auf S. 12", "auf Seite 12"),
        ("S. Müller", "S. Müller"),  # an initial, not a page
        ("s. Abb. 3", "siehe Abbildung 3"),
        ("s. o.", "siehe oben."),
        ("Tab. (2)", "Tabelle (2)"),
        ("Gl. 4", "Gleichung 4"),
        ("Nr. 7", "Nummer 7"),
        ("Nr. sieben", "Nr. sieben"),  # not before a label
        ("Dr. Schmidt", "Doktor Schmidt"),
        ("Prof. Dr. Schmidt", "Professor Doktor Schmidt"),
        ("max. 5 Tage", "maximal 5 Tage"),
        ("12 min. lang", "12 min. lang"),  # the unit's, not "minimal"
        ("im 19. Jh.", "im 19. Jahrhundert."),
        ("50 v. Chr. entstand", "50 vor Christus entstand"),
        ("Hunde usw. Dann", "Hunde und so weiter. Dann"),
        ("Hunde etc.", "Hunde et zetera."),
        ("abb. 3", "abb. 3"),  # a noun abbreviation keeps its case: found only as printed
        ("et al. 2019", "et al. 2019"),
        ("e.g. here", "e.g. here"),  # the English list is not used for German
        # legal forms (#264)
        ("Sachen i. S. v. § 90", "Sachen im Sinne von § 90"),
        ("Sachen i.S.v. § 90", "Sachen im Sinne von § 90"),
        ("Daten i. S. d. § 3", "Daten im Sinne des § 3"),
        ("Abs. 1 i. V. m. Art. 2", "Absatz 1 in Verbindung mit Artikel 2"),
        ("Abs. 1 i.V.m. Art. 2", "Absatz 1 in Verbindung mit Artikel 2"),
        ("§ 28 BDSG a. F. galt", "§ 28 BDSG alte Fassung galt"),
        ("§ 28 BDSG n.F. gilt", "§ 28 BDSG neue Fassung gilt"),
        ("BDSG a. F. Danach", "BDSG alte Fassung. Danach"),
        ("Abs. 1 lit. f", "Absatz 1 Buchstabe f"),
        ("Abs. 1 S. 2", "Absatz 1 Satz 2"),
        ("Absatz 1 S. 2", "Absatz 1 Satz 2"),
        ("Abs. 1a S. 2", "Absatz 1a Satz 2"),
        ("Rn. 12", "Randnummer 12"),
        ("S. 1 Hs. 2", "Satz 1 Halbsatz 2"),
        ("die Hs. B", "die Handschrift B"),  # "Halbsatz" only after a sentence's number
        ("i. S. d. DSGVO", "i. S. d. DSGVO"),  # "der": only before a law's "§", "Art.", "Abs."
        ("§ 28 a. F. BDSG", "§ 28 alte Fassung BDSG"),  # inside the citation, no sentence end
        ("LG Hamburg v. 12.03.2015", "LG Hamburg vom 12.03.2015"),
        ("OLG Köln v. 5. März 2009", "OLG Köln vom 5. März 2009"),
        ("OLG Köln v. 5.März 2009", "OLG Köln vom 5.März 2009"),
        ("Ludwig v. Beethoven", "Ludwig v. Beethoven"),  # "von" before a name: no date
        ("S. 3 v. 12", "Seite 3 v. 12"),  # "von" before a number: no date
        ("v. 5. Kapitel", "v. 5. Kapitel"),  # no month after the day
        ("v. 32.03.2015", "v. 32.03.2015"),  # no day
        ("v. 12.13.2015", "v. 12.13.2015"),  # no month
        ("V. 12.03.2015", "V. 12.03.2015"),  # found only as printed
        ("I. S. v. § 90", "I. S. v. § 90"),
        ("Lit. f", "Lit. f"),
        ("S. 12 und Abs. 2", "Seite 12 und Absatz 2"),
        ("Abs. 2, S. 3", "Absatz 2, Seite 3"),  # not right after the paragraph's number
        ("Kapitel 1 S. 2", "Kapitel 1 Seite 2"),
        ("Grabs. 1 S. 2", "Grabs. 1 Seite 2"),  # "Abs." as a word of its own
    ],
)
def test_german_abbreviations_read(text: str, expected: str) -> None:
    assert said_de(ABBREVIATIONS, text) == expected


def test_english_text_does_not_take_the_german_list() -> None:
    assert said(ABBREVIATIONS, "z. B. and d. h.") == "z. B. and d. h."


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("5 kg", "5 Kilogramm"),
        ("2,5 km", "2,5 Kilometer"),
        ("1.500 m", "1.500 Meter"),
        ("12.345,6 m", "12.345,6 Meter"),
        (",5 l", ",5 Liter"),
        ("2.5 s", "2.5 Sekunden"),  # a decimal point, as statistics print it
        ("3 h", "3 Stunden"),
        ("2 Std.", "2 Stunden."),  # the full stop at the end of the block stays
        ("2 Std. Pause", "2 Stunden Pause"),
        ("20 min", "20 Minuten"),
        ("5 Mio. Euro", "5 Millionen Euro"),
        ("37 °C", "37 Grad Celsius"),
        ("90°", "90 Grad"),
        ("300 K", "300 Kelvin"),
        ("40 m²", "40 Quadratmeter"),
        ("3 cm³", "3 Kubikzentimeter"),
        ("2 km2", "2 Quadratkilometer"),
        ("9,8 m/s²", "9,8 Meter pro Quadratsekunde"),  # #250, D-646
        ("50 km/h", "50 Kilometer pro Stunde"),
        ("5 mg/kg/Tag", "5 Milligramm pro Kilogramm pro Tag"),
        ("5 mg kg⁻¹", "5 Milligramm pro Kilogramm"),
        ("5 Tag", "5 Tag"),  # a word read as a unit only after "pro"
        ("10 kWh", "10 Kilowattstunden"),
        ("1 kWh", "eine Kilowattstunde"),
        ("1 kg", "ein Kilogramm"),
        ("1 s", "eine Sekunde"),
        ("1 m", "ein Meter"),
        ("1 Mio. Euro", "eine Million Euro"),
        ("nach 1 h", "nach einer Stunde"),
        ("mit 1 kg", "mit einem Kilogramm"),
        ("Mit 1 l", "Mit einem Liter"),
        ("für 1 m", "für einen Meter"),
        ("für 1 s", "für eine Sekunde"),
        ("um 1 °C", "um einen Grad Celsius"),
        ("\u22121 °C", "\u22121 Grad Celsius"),
        ("-1 °C", "-1 Grad Celsius"),
        ("±1 m", "±1 Meter"),
        ("1,0 s", "1,0 Sekunden"),
        ("0,1 s", "0,1 Sekunden"),
        ("21 s", "21 Sekunden"),
        ("2\u20131 s", "2\u20131 Sekunden"),  # the end of a range
        ("1-s-Takt", "Ein-Sekunde-Takt"),  # a compound: the uninflected "Ein"
        ("10-s-Takt", "10-Sekunden-Takt"),
        ("ein 5 m langer Stab", "ein 5 Meter langer Stab"),
        ("eine 2 s lange Pause", "eine 2 Sekunden lange Pause"),
        ("Abbildung 2 A", "Abbildung 2 A"),
        ("Gruppe 3 C", "Gruppe 3 C"),
        ("5 m Abstand", "5 Meter Abstand"),
        ("1 A Strom", "ein Ampere Strom"),
        # #228: case after "über", "auf", "ab"; German label joins; "min."
        ("über 1 kg", "über ein Kilogramm"),
        ("auf 1 m", "auf einen Meter"),
        ("ab 1 kg", "ab einem Kilogramm"),
        ("Bedingungen 1 bzw. 2 V", "Bedingungen 1 bzw. 2 V"),
        ("Gruppen 1 sowie 2 K", "Gruppen 1 sowie 2 K"),
        ("Gruppen 1 und 2 K", "Gruppen 1 und 2 K"),
        ("nach 12 min. Pause", "nach 12 Minuten Pause"),
        ("ein 1,5-l-Behälter", "ein 1,5-Liter-Behälter"),
        ("eine 1-kg-Packung", "eine Ein-Kilogramm-Packung"),
        ("z. B. 1-m", "z. B. ein-Meter"),  # no compound after it (nightly seed 7008)
        ("10 %", "10 Prozent"),
        ("10%", "10%"),  # glued: the voice reads it right
        ("um 1 %", "um ein Prozent"),
        ("5 ‰", "5 Promille"),
        ("5 €", "5 Euro"),
        ("für 1 €", "für einen Euro"),
        ("5 GB", "5 GB"),
        ("COVID-19 m", "COVID-19 m"),
        # #229: a dotted unit keeps its full stop before a sentence opener, and only there
        ("2 Std. Danach wurde gewertet.", "2 Stunden. Danach wurde gewertet."),
        ("5 Min. Dann kam er.", "5 Minuten. Dann kam er."),
        ("2 Mio. Er zahlte.", "2 Millionen. Er zahlte."),
        ("2 Mio. (Er zahlte.)", "2 Millionen. (Er zahlte.)"),
        ("3 Mrd. „Die Kosten“", "3 Milliarden. „Die Kosten“"),
        ("2 Mio. Euro", "2 Millionen Euro"),
        ("3 Std. Fahrt", "3 Stunden Fahrt"),
        ("5 Min. Pause", "5 Minuten Pause"),
        ("2 Std. danach", "2 Stunden danach"),  # lower case: no new sentence
        # the first part of a compound opens no sentence (#267)
        ("2 Std. Ein-Euro-Jobs", "2 Stunden Ein-Euro-Jobs"),
        ("2 Std. In\u2010vitro", "2 Stunden In\u2010vitro"),
        ("2 Std. »Danach«", "2 Stunden. »Danach«"),  # a German quote opens it (R4)
    ],
)
def test_german_units_read(text: str, expected: str) -> None:
    assert said_de(UNITS, text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("3x so schnell", "3 mal so schnell"),
        ("2 \u00d7 3", "2 mal 3"),
        ("≈ 5", "ungefähr 5"),
        ("~10 Proben", "etwa 10 Proben"),
        ("y = 2x + 1", "y = 2x + 1"),
        # a citation the citations step removes after "Nx" is gone on a second run (#1233)
        ("Es gilt 3x (Smith, 2019) hier.", "Es gilt 3 mal (Smith, 2019) hier."),
        (
            "Es gilt 3x (Smith, 2019) (Jones, 2020) hier.",
            "Es gilt 3 mal (Smith, 2019) (Jones, 2020) hier.",
        ),
        ("Es gilt 3x (Smith, 2019) > 2x hier.", "Es gilt 3x (Smith, 2019) > 2x hier."),
    ],
)
def test_german_symbols_read(text: str, expected: str) -> None:
    assert said_de(UNITS, text) == expected


def test_a_one_edit_covers_the_number_and_names_it() -> None:
    document = make_document([(BlockKind.PARAGRAPH, "nach 1 h")], "de")
    edits = UNITS.find(document, DE)
    assert [(e.span.start, e.span.end, e.replacement, e.reason) for e in edits] == [
        (5, 6, "einer", '"1" read as "einer"'),
        (7, 8, "Stunde", '"h" read as "Stunde"'),
    ]


def test_english_numbers_keep_their_own_pattern() -> None:
    assert said(UNITS, "1,500 m and 2,5 km") == "1,500 metres and 2,5 km"
    assert said(UNITS, "1 kg") == "1 kilogram"


_GERMAN_TOKENS = [
    "5", "1", "1,0", "0,5", "1.500", "2.5", ",5", "3", "-", "\u2212", "\u2013", " ", " ", " ",
    "\u00a0", "\n", "m", "mg", "kg", "km", "h", "s", "Std.", "Mio.", "K", "A", "\u00b0",
    "\u00b0C", "/", "/(", ")", "\u00b7", "\u00b2", "\u00b3", "\u207b\u00b9", "x", "\u00d7",
    "\u2248", "~", "%", "z. B.", "Z.B.", "u. a.", "(2019)", "S.", "s.", "s. o.", "Abb.", "abb.",
    "Nr.", "usw.", "Dr.", "max.", "min", "min.", "nach", "mit", "für", "Abbildung", "Tag",
    "Strom", "ein", ".", ",", "ä", "ß", "Über", "Danach", "Er", "Euro", "„",
    "m. E.", "m.E.", "h. c.", "l. c.", "E.", "c.",
]  # fmt: skip
_GERMAN_TEXTS = st.lists(st.sampled_from(_GERMAN_TOKENS), min_size=1, max_size=30).map("".join)


@st.composite
def german_unit_documents(draw: st.DrawFn) -> Document:
    """German paragraphs that always hold a unit after "1" and an abbreviation, plus random
    tokens, so every example exercises both German paths."""
    blocks = []
    for _ in range(draw(st.integers(1, 3))):
        text = draw(_GERMAN_TEXTS) + " nach 1 h, 2,5 mg/kg, z. B. " + draw(_GERMAN_TEXTS)
        kind = draw(st.sampled_from([BlockKind.PARAGRAPH, BlockKind.FOOTNOTE, BlockKind.TABLE]))
        blocks.append(Block(kind, text))
    return make_document(blocks, "de")


@given(german_unit_documents())
def test_both_steps_keep_the_contract_on_any_german_document(document: Document) -> None:
    for step in (UNITS, ABBREVIATIONS):
        check_text_step(step, [document], allow_ask=False)


@given(german_unit_documents())
# the "1" that opens a hyphenated compound inside a sentence (#1589)
@example(make_document([(BlockKind.PARAGRAPH, "5 nach 1 h, 2,5 mg/kg, z. B. 1-m-")], "de"))
@example(make_document([(BlockKind.PARAGRAPH, "die 1 %-Hürde")], "de"))
@example(make_document([(BlockKind.PARAGRAPH, "z. B. 55/m⁻¹ und 389 kcal/1628 kJ")], "de"))
def test_german_edits_add_no_digit_and_take_a_number_only_for_one(document: Document) -> None:
    """Replacements hold no digit except a unit's "hoch 2" and those of the power a unit is
    printed with ("m\u207b\u00b9" is "Meter hoch minus 1" after "pro"); the only number a unit edit
    takes is a bare "1", read "ein", "eine", "einem", "einer" or "einen", or "Ein" where it
    opens a hyphenated compound noun, which German writes with a capital ("Ein-Meter-Stab",
    "Ein-Prozent-Hürde") wherever it stands in the sentence (#1589)."""
    unit_edits = UNITS.find(document, DE)
    for edit in ABBREVIATIONS.find(document, DE) + unit_edits:
        text = document.blocks[edit.span.block].text
        removed = text[edit.span.start : edit.span.end]
        said = _digits(edit.replacement.replace("hoch 2", "").replace("hoch 3", ""))
        assert said in ("", _digits(unicodedata.normalize("NFKC", removed))), edit
        if edit.step == "abbreviations":
            assert not _digits(removed), edit
        elif removed[:1] in "0123456789":
            assert removed == "1", edit
            if edit.replacement == "Ein":
                assert _opens_a_compound(edit, unit_edits, text), edit
            else:
                assert edit.replacement in ("ein", "eine", "einem", "einer", "einen"), edit


def _opens_a_compound(one: Edit, unit_edits: list[Edit], text: str) -> bool:
    """The unit read right after the "1" (past its hyphen, or a space read as one) is
    followed by a hyphen, so the "1" starts a compound."""
    end = one.span.end
    return any(
        unit.span.block == one.span.block
        and (
            (unit.span.start == end + 1 and text[end] == "-")
            or (unit.span.start == end and unit.replacement.startswith("-"))
        )
        and text[unit.span.end : unit.span.end + 1] == "-"
        for unit in unit_edits
    )


@given(german_unit_documents())
def test_a_dotted_unit_never_takes_the_full_stop_before_a_sentence_opener(
    document: Document,
) -> None:
    """#229: a unit's edit that takes a full stop along never stands before a sentence
    opener; the full stop is either read with the unit or left right after it."""
    for edit in UNITS.find(document, DE):
        text = document.blocks[edit.span.block].text
        if text[edit.span.end - 1 : edit.span.end] == ".":
            assert not opens_sentence(text, edit.span.end, "de"), edit


def test_the_sentence_openers_load_and_hold_no_noun() -> None:
    openers = sentence_openers("de-AT")
    assert {"Der", "Danach", "Er", "Im", "Wie"} <= openers
    listed = units("de")
    assert listed is not None
    nouns = {word for unit in listed.units for word in (unit.singular, unit.plural)}
    nouns |= {word for word in listed.magnitudes.values()}
    nouns |= {entry.reads for entry in abbreviations("de") or () if entry.reads[:1].isupper()}
    nouns |= set(_NOUN_ENDINGS)
    assert not openers & {word for noun in nouns for word in noun.split()}
    # nor a word that is also a noun after an ordinal ("der 3. Laut", #267)
    assert not openers & {"Laut", "Ich", "Sein", "Nichts", "Etwas", "Ja", "Nein", "Mal", "Teil"}


def test_the_english_sentence_openers_load_and_hold_no_unit_name_or_one_letter() -> None:
    # after "A." or "U.S." only these start a sentence (#477, D-744): no name, no noun, and no
    # one-letter word, which is an initial as often ("A. A. Milne", "J. I. Smith")
    openers = sentence_openers("en-GB")
    assert {"The", "Then", "However", "We", "In"} <= openers
    assert all(len(word) > 1 for word in openers)
    listed = units("en")
    assert listed is not None
    nouns = {word for unit in listed.units for word in (unit.singular, unit.plural)}
    nouns |= {entry.reads for entry in abbreviations("en") or () if entry.reads[:1].isupper()}
    assert not openers & {word.capitalize() for noun in nouns for word in noun.split()}
    assert not openers & {"Census", "Bureau", "Researchers", "Army", "Tolkien", "Smith"}
    # nor a word that is also a surname after an initial ("Y. He", "X. An", #547)
    assert not openers & {"He", "Her", "An", "So", "To", "On", "Or", "Still", "Even"}


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('openers = ["Dann", "Dann"]', "listed twice"),
        ('openers = ["dann"]', "not one capitalised word"),
        ('openers = ["Vor allem"]', "not one capitalised word"),
        ('openers = ["Dann"]\nextra = 1', "unknown keys"),
        ("openers = []", "must be a list"),
    ],
)
def test_a_broken_opener_list_names_the_file(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message) as error:
        parse_sentence_openers("de/sentence_openers.toml", text)
    assert "de/sentence_openers.toml" in str(error.value)


@pytest.mark.deep
def test_random_german_token_soup_never_gives_overlapping_or_bad_edits() -> None:
    rng = random.Random(113)  # noqa: S311 (a fixed seed for a repeatable fuzz, not secrecy)
    count = 30_000 if os.environ.get("HYPOTHESIS_PROFILE") == "nightly" else 2_000
    for _ in range(count):
        text = "".join(rng.choice(_GERMAN_TOKENS) for _ in range(rng.randint(1, 25)))
        document = make_document([(BlockKind.PARAGRAPH, text)], "de")
        for step in (UNITS, ABBREVIATIONS):
            check_edits(document, step.find(document, DE))


def _both_runs_de(text: str) -> tuple[str, str]:
    document = make_document([(BlockKind.PARAGRAPH, text)], "de")
    first = spoken_text(run_steps(document, DE, strict=True).script())
    again = make_document([(BlockKind.PARAGRAPH, first)], "de")
    return first, spoken_text(run_steps(again, DE, strict=True).script())


@pytest.mark.parametrize(
    "printed",
    ["nach 1 h mit 1 kg", "40 m² und 9,8 m/s²", "z. B. S. 12, s. o.", "5 Mio. Euro",
     "Müller u. a. (2019)", "1 Mio.", "3x so schnell", "2 Std. Danach mehr", "2 Std. Fahrt",
     "2,5 m. E. hier", "Dr. h. c. Müller", "2,5 l. c. Danach", "So ist es m. E."],
)  # fmt: skip
def test_german_units_and_abbreviations_read_the_same_on_a_second_run(printed: str) -> None:
    first, again = _both_runs_de(printed)
    assert first == again


@pytest.mark.parametrize(
    ("printed", "read"),
    [
        # #336 (D-605): "~" before a minus sign at a line end reads "about", as before "-\n"
        ("It is ~\u2212\n5 here.", "It is about \u2212 5 here."),
        ("It is \u223c\u2212\n5 here.", "It is about \u2212 5 here."),
        ("It is ~\u2212\nx here.", "It is ~\u2212 x here."),
    ],
)
def test_a_tilde_before_a_minus_sign_at_a_line_end(printed: str, read: str) -> None:
    assert said(UNITS, printed) == read


# ---- v1.2 follow-ups: readings of signs and joins count as printed (#320, #321, D-605) ----


@pytest.mark.parametrize(
    ("printed", "read"),
    [
        # the statistics step's reading of "=" (and of "≤", "≥") is an operator before "2x"
        ("Let f(x) equals 4x.", "Let f(x) equals 4x."),
        ("y less than or equal to 2x", "y less than or equal to 2x"),
        ("y greater than or equal to 2x", "y greater than or equal to 2x"),
        ("4x equals y", "4x equals y"),
        # a bare "less than" or "greater than" is prose: "times" as before
        ("less than 2x slower", "less than 2 times slower"),
        ("greater than 2x faster", "greater than 2 times faster"),
        # a word that only ends in "equals" is no operator
        ("Coequals 4x here.", "Coequals 4 times here."),
    ],
)
def test_an_x_after_a_read_comparison_sign_is_the_variable(printed: str, read: str) -> None:
    assert said(UNITS, printed) == read


def test_the_said_signs_are_the_statistics_steps_readings() -> None:
    """The words the units step counts as signs are the statistics step's readings of signs
    it counts (#320); since #1113 they come from the readings, not a copy."""
    from sci2audio.textprep.statistics import OPERATORS
    from sci2audio.textprep.units import _OPERATORS, _SAID_SIGNS_EN, _said_operators_en

    assert set(_said_operators_en()) == {OPERATORS[sign] for sign in _SAID_SIGNS_EN}
    assert all(sign in _OPERATORS for sign in _SAID_SIGNS_EN)
    assert "less than" not in _said_operators_en()  # a bare one is prose (D-605)


@pytest.mark.parametrize(
    ("printed", "read"),
    [
        (
            "Die Bedingungen 1 beziehungsweise 2 V und mehr.",
            "Die Bedingungen 1 beziehungsweise 2 V und mehr.",
        ),
        ("Die Bedingungen 1 resp. 2 V und mehr.", "Die Bedingungen 1 resp. 2 V und mehr."),
        (
            "Die Bedingungen 1 respektive 2 V und mehr.",
            "Die Bedingungen 1 respektive 2 V und mehr.",
        ),
        ("Es liegen 2 V an.", "Es liegen 2 Volt an."),
    ],
)
def test_german_label_joins_count_in_their_read_form(printed: str, read: str) -> None:
    assert said_de(UNITS, printed) == read


@pytest.mark.parametrize(
    ("printed", "read"),
    [
        # #335 (D-605): the numbers step reads "17/20" as "17 out of 20"; no unit is read
        # after it, as after the printed fraction
        ("It was 17 out of 20 kg here.", "It was 17 out of 20 kg here."),
        ("It was 17 out of 20 s⁻¹ here.", "It was 17 out of 20 s⁻¹ here."),
        ("Out of 20 kg, 5 went.", "Out of 20 kilograms, 5 went."),
        ("It is 20 kg here.", "It is 20 kilograms here."),
    ],
)
def test_no_unit_after_a_fraction_read_out_of(printed: str, read: str) -> None:
    assert said(UNITS, printed) == read


def test_a_number_with_more_digits_before_out_of_keeps_its_unit() -> None:
    """Pins the look-behind of `_out_of` (#359): "1,017 out of" is no
    reading of a fraction (the numbers step reads none with a 4-digit numerator)."""
    assert said(UNITS, "It was 1,017 out of 20 kg.") == "It was 1,017 out of 20 kilograms."
    assert said(UNITS, "It was 2.5 out of 20 kg.") == "It was 2.5 out of 20 kilograms."


# ---- the readings the 1.5.0 mutation run found unpinned (#1124) -------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # a unit ends where a word cannot go on: not before "_" or a combining mark, but
        # before the slash of a "≠" printed as two characters
        ("It is 5 m_1 here.", "It is 5 m_1 here."),
        ("It is 5 m\u0302 here.", "It is 5 m\u0302 here."),
        ("The area 5 m\u00b2\u0338=1 here.", "The area 5 square metres\u0338=1 here."),
        # at most two blank characters between a number and its unit
        ("It is 5   kg.", "It is 5 kg."),
        # no unit after the numbers step's "out of" or "to the power of", at the block start too
        ("17 out of 20 kg went.", "17 out of 20 kg went."),
        ("to the power of 2 m", "to the power of 2 m"),
        # a magnitude letter after a power is no "million": set apart after superscripts,
        # left glued after a caret
        ("It is 10^6M here.", "It is 10^6M here."),
        ("It has 10\u2076M cells.", "It has 10\u2076 M cells."),
        ("~\u00d710\u2078B", "~ times 10\u2078 B"),
        # "A-1" is a name, no number of a unit; "A" before a word in lower case is no unit
        ("See A-1 m here.", "See A-1 m here."),
        ("A 5 A iPhone charger.", "A 5 A iPhone charger."),
        # the article that makes a unit singular, at the block start too
        ("a 5 km race", "a 5 kilometre race"),
        # "1" ends a range after a digit, a dash and at most one space; after a no-break
        # space or two spaces it is one hour
        ("2\u2013\u00a01 h", "2\u2013 1 hour"),
        ("2\u2013 1 h", "2\u2013 1 hours"),
        ("2\u2013  1 h", "2\u2013 1 hour"),
        # a plain "2" is a power only after a length or a second behind "per", a plain "-1"
        # only after a second unit
        ("5 g/h2", "5 grams/h2"),
        ("5 m-1", "5 metres-1"),
        # what follows a unit in brackets, or glued after an angstrom
        ("3 J/(kg\u00b7K) m", "3 joule metres per kilogram per kelvin"),
        ("3 W/(m\u00b2)\u00b7s", "3 watt seconds per square metre"),
        ("It takes 5 min/(sample).", "It takes 5 minutes/(sample)."),
        ("3.6eV\u02daA-1", "3.6 electronvolts per angstrom"),
        ("3.6eV\u02daAx", "3.6 electronvolts\u02daAx"),
        ("3.6eV\u02daA s", "3.6 electronvolt angstrom seconds"),
        # inside the brackets: a negative power, a space or a dot operator between units
        ("3 J/(kg-1)", "3 joules/(kg-1)"),
        ("3 J/(kg K-1)", "3 joule kelvin per kilogram"),
        ("3 J/(kg\u22c5K)", "3 joules per kilogram per kelvin"),
        ("3 J/(kg K)", "3 joules per kilogram per kelvin"),
        # a unit after "per" at the block end
        ("It costs 2 euros per m\u00b3", "It costs 2 euros per cubic metre"),
    ],
)
def test_units_read_at_the_edges_of_their_rules(text: str, expected: str) -> None:
    assert said(UNITS, text) == expected


def test_a_label_word_counts_up_to_64_characters_before_the_number() -> None:
    """The look-back that keeps long blocks linear: a list of labels that starts further
    back is read as prose, so its last number takes the unit."""
    near = "Figures 1A, 1B, 1C, 1D, 1E, 1F, 1G, 1H, 1I, 1J, 1K, 1L, 1M, and 2 m"
    far = "Figures 1A, 1B, 1C, 1D, 1E, 1F, 1G, 1H, 1I, 1J, 1K, 1L, 10M, and 2 m"
    assert said(UNITS, near) == near
    assert said(UNITS, far) == (
        "Figures 1A, 1B, 1C, 1D, 1E, 1F, 1G, 1H, 1I, 1J, 1K, 1L, 10M, and 2 metres"
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # an x is the variable after a sign; after an arrow of logic or a bare comparison
        # sign it reads "times", as the readings of those signs do on a second run
        ("A \u21d0=> 3x", "A \u21d0=> 3 times"),
        ("=> 3x", "=> 3 times"),
        ("y =>> 3x", "y =>> 3x"),
        ("A -> 3x", "A -> 3x"),
        ("-> 3x", "-> 3x"),
        ("A -> 3x \u2190\u2212", "A -> 3x \u2190\u2212"),
        ("\u2190\u2212> 3x", "\u2190\u2212> 3 times"),
        ("A \u2190\u2212> 3x", "A \u2190\u2212> 3 times"),
        ("A>3x", "A>3 times"),
        ("> 3x", "> 3 times"),
        ("< 3x faster!", "< 3 times faster!"),
        ("A < 3x", "A < 3 times"),
        ("x < 3x", "x < 3x"),
        ("X < 3x", "X < 3x"),
        ("y\n< 3x", "y < 3 times"),
        ("[1, 2] < 3x", "[1, 2] < 3 times"),
        # ... and after the x
        ("So 3x>=A.", "So 3x>=A."),
        ("So 3x >\ny.", "So 3x > y."),
        ("So 3x >y.", "So 3x >y."),
        ("So 3x>2.", "So 3 times >2."),
        ("So 3x < 2.", "So 3 times < 2."),
        ("It took 3x >2h.", "It took 3 times >2h."),
        ("So 3x=>A.", "So 3 times =>A."),
        # a citation the citations step removes after "Nx" or after the sign is gone on a
        # second run, so what stands past it decides (#1233)
        ("So 3x > (Smith, 2019) 2x.", "So 3 times > (Smith, 2019) 2 times."),
        ("So 3x < (Smith, 2019) 2x.", "So 3 times < (Smith, 2019) 2 times."),
        ("So 3x (Smith, 2019) > 2x.", "So 3 times (Smith, 2019) > 2 times."),
        ("So 3x (Smith, 2019) here.", "So 3 times (Smith, 2019) here."),
        ("So 3x > (Smith, 2019) y.", "So 3x > (Smith, 2019) y."),
        ("So 3x > (a) 2x.", "So 3x > (a) 2 times."),
        # ... and the words of a sign past it count as right after "Nx", as on a second run
        ("So 3x (Smith, 2019) minus 2.", "So 3x (Smith, 2019) minus 2."),
        ("So 3x (Smith, 2019) greater than y.", "So 3x (Smith, 2019) greater than y."),
        ("So 3x (Smith, 2019) times 2.", "So 3x (Smith, 2019) times 2."),
        # ... and so does a second citation right after the first, spaced or glued
        ("So 3x (Smith, 2019) (Jones, 2020) here.", "So 3 times (Smith, 2019) (Jones, 2020) here."),
        ("So 3x (Smith, 2019)(Jones, 2020) here.", "So 3 times (Smith, 2019)(Jones, 2020) here."),
        (
            "\u2190\u221212x and 12x\u2212\u2192 M",
            "\u2190\u221212 times and 12 times \u2212\u2192 M",
        ),
        ("12x \u2212\u2212\u2192 y", "12 times \u2212\u2212\u2192 y"),
        ("12\u00adx\u00ad\u2212\u2212\u2192 M", "12\u00ad times \u00ad\u2212\u2212\u2192 M"),
        # the readings of a minus sign and of "less than" count as the signs
        ("minus 3x", "minus 3x"),
        ("Plus\u2013minus 3x", "Plus\u2013minus 3 times"),
        ("So 3x minus\n2.", "So 3x minus 2."),
        ("So 3x less than (a).", "So 3x less than (a)."),
        # the word "times" counts as the sign only as a word of its own, after or before a
        # few spaces and no line break
        ("a times\n5x", "a times 5 times"),
        ("Sometimes  5x", "Sometimes 5 times"),
        ("(xtimes 5x)", "(xtimes 5 times)"),
        ("a 5x\ntimes 3 grid", "a 5 times times 3 grid"),
        ("5x    times 3", "5 times times 3"),
        ("5x X times 3", "5 times X times 3"),
        ("a 5x timeshare", "a 5 times timeshare"),
        ("5x times2.", "5 times times2."),
        # a letter or a sign further on is no operator
        ("y = X 5x", "y = X 5 times"),
        ("5x   + 1", "5 times + 1"),
        ("a 5x\n+ 1", "a 5 times + 1"),
        ("5x X+ 1", "5 times X+ 1"),
        ("a 5x X-ray zoom", "a 5 times X-ray zoom"),
        ("It ran 2x", "It ran 2 times"),
        # a raised sign then a digit after the x is a power; then a letter it is not
        ("3x\u207b\u00b2 here", "3x\u207b\u00b2 here"),
        ("3x\u207bX", "3 times \u207bX"),
        ("A grid of 11 x1x1 cells.", "A grid of 11 times 1 times 1 cells."),
        # English reads ".45" as a number only after its own decimal point
        ("In 2019 x .45", "In 2019 x .45"),
    ],
)
def test_the_x_reads_times_or_stays_a_variable_by_what_stands_around_it(
    text: str, expected: str
) -> None:
    assert said(UNITS, text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # "~" right after a digit stays, at the block start and after a no-break space too;
        # after a line break, a letter or a unit's power it is "about"
        ("5~10 runs", "5~10 runs"),
        ("range\u00a05~10", "range 5~10"),
        ("From 5\n~10 runs.", "From 5 about 10 runs."),
        ("a 10X ~5 gain", "a 10 times about 5 gain"),
        ("5\u00c52~3", "5 square angstroms about 3"),
    ],
)
def test_a_tilde_reads_about_by_what_stands_before_it(text: str, expected: str) -> None:
    assert said(UNITS, text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("A \u21d0=> 3x", "A \u21d0=> 3x"),
        ("kleiner als 3x", "kleiner als 3x"),
        ("am 12.03.2019 x .45", "am 12.03.2019 mal .45"),
        ("x^2 x^2", "x^2 x^2"),
        ("Also 5 Ampere hoch 2 K.", "Also 5 Ampere hoch 2 K."),
        ("Es dauert 5 min/(Probe).", "Es dauert 5 Minuten/(Probe)."),
        # "1" before a unit and a hyphen starts a compound only after a space
        ("Ein 1 \u20ac-T-Shirt.", "Ein Ein-Euro-T-Shirt."),
        ("Eine 1kg-Packung.", "Eine ein Kilogramm-Packung."),
        # "pro Std." keeps its full stop at the block end, and only there or before an opener
        ("Es kostet 3 Euro pro Std.", "Es kostet 3 Euro pro Stunde."),
        ("Es kostet 3 Euro pro Std. Fahrt.", "Es kostet 3 Euro pro Stunde Fahrt."),
        # a court's file number keeps its letter; a "W" after it, or before it, is "Watt"
        (
            "OLG Hamm, Az. 2 W 12/07; die Lampe hat 13 W Leistung.",
            "OLG Hamm, Az. 2 W 12/07; die Lampe hat 13 Watt Leistung.",
        ),
        ("Az. 13 W 17/12 und 5 W", "Az. 13 W 17/12 und 5 Watt"),
        ("Az. 3-10 O 86/12 und 3/4 davon", "Az. 3-10 O 86/12 und 3/4 davon"),
        (
            "Das Gericht hat im Az. 13 W 17/12 entschieden. Das Urteil (Az. 2 W 12/07) nennt 5 W.",
            "Das Gericht hat im Az. 13 W 17/12 entschieden. Das Urteil (Az. 2 W 12/07) nennt "
            "5 Watt.",
        ),
    ],
)
def test_german_units_and_symbols_read_at_the_edges_of_their_rules(
    text: str, expected: str
) -> None:
    assert said_de(UNITS, text) == expected


@pytest.mark.parametrize(
    ("language", "text", "expected"),
    [
        # the day of an ISO date is no quantity of the unit after it (#2057) ...
        ("en", "On 2019-03-12 W it was.", "On 2019-03-12 W it was."),
        ("en", "On 2019-03-\n12 h it was.", "On 2019-03- 12 h it was."),  # a break as a space
        ("de", "Am 2019-03-12 kW war es.", "Am 2019-03-12 kW war es."),
        ("de", "Az. 2019-03-12 W 17/12.", "Az. 2019-03-12 W 17/12."),
        # ... but a number after it is, and so is the day of a date the month does not have
        ("en", "On 2019-03-12, 5 W it was.", "On 2019-03-12, 5 watts it was."),
        ("de", "Am 2019-03-12, 5 W war es.", "Am 2019-03-12, 5 Watt war es."),
        ("en", "On 2019-02-30 W it was.", "On 2019-02-30 watts it was."),
        ("de", "Es waren 3-12 W.", "Es waren 3-12 Watt."),
    ],
)
def test_no_unit_is_read_after_the_day_of_an_iso_date(
    language: str, text: str, expected: str
) -> None:
    reading = said(UNITS, text) if language == "en" else said_de(UNITS, text)
    assert reading == expected


@pytest.mark.parametrize(
    ("language", "text", "expected"),
    [
        # a letter before "less than" is a variable unless it is a unit ("V") or a word
        ("en", "X less than 2x", "X less than 2x"),
        ("en", "V less than 2x", "V less than 2 times"),
        ("en", "y > 3x", "y > 3x"),
        # the language's own words join a list of labels
        ("de", "Gruppen 1 und 2 K", "Gruppen 1 und 2 K"),
        ("de", "Bedingungen 1 bzw. 2 V", "Bedingungen 1 bzw. 2 V"),
    ],
)
def test_the_compiled_lists_read_variables_and_label_joins(
    language: str, text: str, expected: str
) -> None:
    reading = said(UNITS, text) if language == "en" else said_de(UNITS, text)
    assert reading == expected


def _said_by_block(document: Document) -> list[str]:
    script = run_steps(document, EN, steps=(UNITS,), strict=True).script()
    return [
        spoken_text(piece for piece in script if piece.span.block == index)
        for index in range(len(document.blocks))
    ]


def test_a_paragraph_after_a_furniture_block_is_read() -> None:
    document = make_document(
        [(BlockKind.FURNITURE, "Page 5 of 9"), (BlockKind.PARAGRAPH, "It took 5 mg")]
    )
    assert _said_by_block(document) == ["Page 5 of 9", "It took 5 milligrams"]


def test_a_unit_before_a_hidden_run_is_read_as_without_it() -> None:
    """The page-break number "13" glued to "°C" is a hidden run, which a second run never
    sees: "°C" is read as at the end of a word."""
    document = make_document(
        [(BlockKind.PARAGRAPH, "at 37 °C13 here")],
        tags={0: [(8, 10, ("span", "epub:pagebreak"))]},
    )
    assert _said_by_block(document) == ["at 37 degrees Celsius13 here"]


def test_a_letter_after_a_raised_exponent_is_a_unit_not_a_magnitude() -> None:
    """The "4" is raised only by its run: "104K" is read as "10⁴K", "kelvin"."""
    document = make_document(
        [(BlockKind.PARAGRAPH, "At 104K the gas glows.")], tags={0: [(5, 6, "sup")]}
    )
    assert _said_by_block(document) == ["At 104 kelvin the gas glows."]


@pytest.mark.parametrize(
    ("text", "units"),
    [
        ("Es waren 0,05 s. u. hier.", []),  # "siehe unten" starts at the "s" (#1370)
        ("Es waren 2,5 s. o. hier.", []),
        ("Es waren 0,05 s. Und dann.", ["Sekunden"]),  # "s." alone: the unit ends a sentence
        ("Es waren 0,05 s. S. 4.", ["Sekunden"]),
        ("Es waren 5 m u. a. hier.", ["Meter"]),  # "u. a." starts after the unit
    ],
)
def test_a_german_unit_letter_that_starts_a_two_part_abbreviation_is_no_unit(
    text: str, units: list[str]
) -> None:
    assert [found.words for found in readings.readings_of("units", text, "de")] == units


def _units_read(*texts: str) -> list[list[str]]:
    """The printed text each units edit replaces, block by block."""
    document = make_document([(BlockKind.PARAGRAPH, text) for text in texts])
    edits = UNITS.find(document, EN)
    return [
        [text[e.span.start : e.span.end] for e in edits if e.span.block == index]
        for index, text in enumerate(texts)
    ]


def test_a_unit_that_starts_a_word_joined_at_a_line_end_is_no_unit() -> None:
    """#1287: the line-end hyphen step joins "mi-" and "ce" into "mice", which is no unit, so
    "mi" is not read "miles" ("milesce"); as a second run sees "mice", the words agree."""
    assert _units_read("It holds 1234 mi-\nce here.", "It took 5 min-\nutes.") == [[], []]


def test_a_unit_before_a_line_end_hyphen_the_document_keeps_is_read() -> None:
    """#1287, #2164: "km" is a unit unless the document itself joins the word."""
    assert _units_read("A 10 km-\nlong road.", "It is km-long.") == [["km"], []]
    assert _units_read("A 10 km-\nlong road.") == [["km"]]
    assert _units_read("A 10 km-\nlong road.", "It is kmlong.") == [[], []]


def test_a_unit_at_the_end_of_a_block_with_a_joined_word_is_read() -> None:
    """#1287: only a hyphen after the unit makes it the first part of a split word; the end
    of the block does not."""
    assert _units_read("A split vari-\nable is 5 km") == [["km"]]
