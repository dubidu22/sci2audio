# ruff: noqa: RUF001, RUF002, RUF003
# (minus signs, dashes, primes and math letters are what these rules are about)
"""Numbers the voice reads wrong (TP-09, TP-13, #67): ranges, minus signs, counts, powers.

misaki, the voice's English front end, reads ordinary numbers, years and dates well and
they are left to it (D-54, D-176). This step proposes `replace` edits only where it reads a
number wrong; digits stay digits for the voice wherever it can read them, and each reason
quotes the printed text.

- N1: a minus sign (U+2212) before a number read "minus"; misaki loses the point of "−.32".
- N2 (D-183): ranges read "to": "3–5", "1.2–3.4", "2010–15", and "18-25" with a hyphen
  between plain numbers only.
- N3 (D-182): misaki reads every bare four-digit number as a year; one that the context
  marks as a count gets a thousands comma ("1234 participants" → "1,234"), before any unit
  the units step reads too ("2019 kg" → "2,019 kilograms", #563; "2019 kWh", #1349), and so
  does one before "=" or "equals" unless it is year-like (#844), and one before "×", the word
  "times" or an "x" the units step reads "times" (glued, spaced, capital, before a digit;
  #844, #870); a year-like one there too ("2,019 times", "2,019 times 3"), unless a number of
  three or more digits follows (a size, "1920x1080", #870) or a word before makes it a year
  ("in 2019 times", #871). A range of them is judged as one number, both ends alike ("2,019
  to 2,020 kilograms", "In 2019 to 2020 patients", #1349). A power's exponent is no count:
  "x¹¹¹² participants" is "x to the power of 1112 participants" on both runs (#1897).
- N4 (D-184): trailing zeros kept ("2.50" → "2 point 5 0"); misaki drops them.
- N5, N6 (D-187): powers: "10⁶", "10^-4", "× 10−4", "x²", and "(I − P)⁻¹" (#589). An
  exponent whose raise only its run shows (a `sup` tag, or set small and raised:
  `footnotes.raised_exponents`) is read as if printed in superscripts, and one no rule here
  or in the units step reads is written so ("2⁸"), since "28" is another number (#576).
  An "x" between a power read in words ending in a number and a number reads "times" ("x¹ x
  3" is "x to the power of 1 times 3", #1906).
- N7, N8 (D-186): ratios "3:1" read "3 to 1"; fractions "1/2" read "1 half", "17/20" read
  "17 out of 20", and an "x" between one and a number "times" (#1903).
- N9 (D-188): ISO dates read "12 March 2019", and an "x" between one and a number "times"
  (#1500). A slash date's order is the language tag's region's alone (#131): en-US reads
  "03/12/2019" "March 12, 2019", en-GB "3 December 2019"; every other tag leaves it as
  printed, as do a two-digit year and an impossible date.
- N10 (D-189): digits grouped by thin or no-break spaces ("50 000") read as one number.
- R1 (D-185): Roman numerals after "Phase", "Type", "War" and similar read as numbers. A lone
  "I" that ends the run after a comma is the pronoun ("In Part II, I show", #2241).
- E1 (D-812): in a document that cites two editions, a page reference "(153/150)" read
  "(page 153, or 150)": the citation step's shape (`citations.edition_readings`), read here
  so that it is read where the citations are; with citations removed, its removal wins. It
  is judged without the links the links step removes, as a second run sees it. So are the
  pages of a citation of two editions ("(1988/2019, page 153, or 150)") and, in German, a
  page pair after a page word ("Seite 153 beziehungsweise 150", #1414).

Units, %, ≈, ×, ° and µ are the units step's (#68, D-178).
"""

from __future__ import annotations

import bisect
import calendar
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from functools import cache
from itertools import pairwise
from types import MappingProxyType

from sci2audio.core import Document, Edit, Span
from sci2audio.textprep.adverts import road_directions
from sci2audio.textprep.characters import ACCENTS
from sci2audio.textprep.charges import signs_read
from sci2audio.textprep.chemistry import formula_amounts, molar_signs, reactions
from sci2audio.textprep.citations import edition_readings, edition_signal
from sci2audio.textprep.daily_life import amounts_of_a_day
from sci2audio.textprep.day_pairs import day_pairs, months_of_a_year
from sci2audio.textprep.doubts import Doubt, Findings, Option, doubt_id
from sci2audio.textprep.footnotes import as_superscripts, raised_exponents
from sci2audio.textprep.fraction_units import fractions_with_units, time_signatures
from sci2audio.textprep.inline_maths import numbered_maths
from sci2audio.textprep.lab_amounts import lab_amounts, years_told
from sci2audio.textprep.list_dots import list_dots
from sci2audio.textprep.measure_ranges import measure_ranges
from sci2audio.textprep.measures import (
    per_body_surface,
    primes_read,
    rates_by_area,
    running_times,
    scales_of_ten,
)
from sci2audio.textprep.money import CURRENCIES, fine_prices_en, short_amounts_en
from sci2audio.textprep.notation import (
    GLUED_MINUS,
    POWER_RANGE,
    RANGE_TO_EN,
    ROMAN,
    ROMAN_PART,
    RUN_SEP,
    SQUARED_STATISTICS,
    STOP_DASH,
    SUPER,
    SUPER_DIGIT,
    SUPERSCRIPTS,
    WINDOW,
    Candidate,
    after_standard,
    arrows,
    as_one_arrow,
    bracket_powers,
    bracket_ranges,
    dash_minuses,
    e_numbers,
    english_ranges,
    exponent_words,
    fold,
    fraction_powers,
    glued_to_a_word,
    iso_dates,
    outside_glued_runs,
    part_numbers,
    phone_numbers,
    pick,
    range_reason,
    ratios,
    roman_candidates,
    roman_value,
    slash_labels,
    text_before,
    to_edits,
    unit_follows,
    verse_candidates,
)
from sci2audio.textprep.numbers_de import (
    FRACTIONS_OF_ONE,
    MONTHS,
    dash_run_read,
    find_numbers_de,
    mixed_with_units,
    read_with_its_unit,
    tildes_read_after,
    unit_glued,
    unit_powers,
    unit_read_after_per,
    unsaid_unit_powers,
    x_read_after,
)
from sci2audio.textprep.numeral_nouns import numbered_names, numbers_things
from sci2audio.textprep.paired_amounts import paired_amounts
from sci2audio.textprep.plain_maths import typed_powers
from sci2audio.textprep.raised_powers import closed_powers, exponent_printed, function_classes
from sci2audio.textprep.readings import (
    BlockView,
    Reading,
    Removed,
    Words,
    ending_at,
    first_from,
    holding,
    read_in_full_to,
    readings_of,
    second_run,
    words_of,
)
from sci2audio.textprep.rulers import rulers_en
from sci2audio.textprep.slash_pairs import decimal_scores, slash_pair
from sci2audio.textprep.steps import Category, Stage, StepContext, TextStep
from sci2audio.textprep.wording import footnote_word
from sci2audio.textprep.wordlists import region_of, sentence_openers

# --- N1 minus sign ---------------------------------------------------------------------------
# U+2212 minus, and U+2012 figure dash where no number stands before it (between two numbers
# it is a range dash, N2); the ASCII hyphen-minus is read right by the voice
# its number may stand on the next line ("−" at a line end): a second run sees the joined
# "− 5" and reads it so (#336, D-605). Not glued after a closing bracket ("(I − P)−1", an
# inverse whose raise was lost, may as well be "f(x) minus 1": left as printed, #527; with
# its raise in its run it is a power, #589);
# "←−0" is one arrow and a number (`arrows`, the first rule)
_MINUS = re.compile(r"(?<![\w.,)\]}])(?:\u2212|(?<!\d)(?<!\d\s)\u2012)(?P<space> ?|\n)(?=\.?\d)")
_ACCENT_CHARS = "".join(ACCENTS)

# --- N2 ranges: `english_ranges` in notation, shared with the units step (#617) -------------

# --- N3 four-digit counts -------------------------------------------------------------------
# a glued "x" or "X" is let through, before a digit too: the units step may read it "times"
# ("1234x larger", "1234x5", "1234X", #844, #870), and any glued letter: only a unit the units
# step reads there makes a count of it ("2019kg", #563), since no word or sign follows the
# number otherwise; the slash of "389 kcal/1628 kJ" parts two amounts (#2979)
_FOUR_DIGITS = re.compile(
    r"(?:(?<![\w.,/])|(?<=\bkcal/)|(?<=\bkJ/))[1-9]\d{3}"
    r"(?:(?!(?![xX])\w|[xX](?!\d)\w|[.,]\d|\s+point\s+\d)|(?=[^\W\d_]))"
)
_DOUBT = "year-or-count"
_YEAR, _COUNT = "a", "b"
_YEAR_OPTION = Option(_YEAR, "a year")
# on German text, where the year is the reading in words and the count stays (#1676)
_COUNT_OPTION = Option(_COUNT, "a count, read as printed")
_DOUBT_QUESTION = "Is this number a year, or a count of what follows it?"
_AFTER_OPERATOR = re.compile(r"[=<>\u2264\u2265\u2248~]\s*\Z")
# a sign after the number that the statistics step reads "equals", or that word as a second
# run sees it (#844); not "==" or "=\u21d2", which no step reads "equals"
_BEFORE_EQUALS = r"\s*=(?![=\u21d2])|\s+{equals}\b"
# a number of three or more digits, "1,080" too: after a times sign it makes a size, whose
# first number is no count ("1920x1080", #870); a second run sees it after "times" too, while
# a smaller factor follows a count there ("2,019 times 3", #871)
_SIZE = r"(?P<size>\s*(?:\d{1,3}(?:,\d{3})+|\d{3,})(?!\d))?"
# the times sign the units step reads "times", or that word as a second run sees it (#844)
_BEFORE_TIMES = r"(?:\s*\u00d7|\s+{times}\b)" + _SIZE
# an "x" the units step may read "times": glued, or after one space (#870)
_X_AFTER = re.compile(r" ?[xX]" + _SIZE)
_YEAR_LIKE = range(1500, 2100)
# the word after a number, maybe split at line ends ("x-" and "s", "x-", "s-" and "es"), which
# the line-end hyphen step joins with or without each hyphen before a second run sees it
# (#1218, #1238)
_NEXT_WORD = re.compile(r"\s+(?P<word>[a-z][a-z'-]*(?:(?<=-)\n[a-z][a-z'-]*)*)")
# a quarter, a half or a financial year, which a year follows: "Q3 2020 vs.", "H1 2019 sales"
# (#2655)
_PERIOD_BEFORE = re.compile(r"(?<![\w-])(?:Q[1-4]|[1-4]Q|H[12]|FY)\s+\Z")
# a price, whose year follows: "3 US dollars 2020 vs. 4 US dollars 2021" (#2985)
_PRICE_BEFORE = re.compile(
    rf"\d(?: (?:thousand|million|billion|trillion))? (?:{'|'.join(sorted(CURRENCIES))})\s+\Z"
)
_PREVIOUS_WORD = re.compile(r"(?P<word>[A-Za-z]+)\.?\s+\Z")
# words ending in "s" that are not plural nouns: "ACL 2023 is", "in 2019 was"
_NOT_PLURAL = frozenset(
    {"is", "was", "has", "his", "its", "this", "thus", "as", "yes", "does", "goes", "whereas"}
    | {"versus", "plus", "minus", "less", "unless", "always", "perhaps", "towards", "besides"}
)
# "1234 feet" is a count, as "1234 ft" and "1234 miles" are (#1287); "ppl." is "people" (#2916)
_PLURALS = frozenset(
    {"people", "ppl", "children", "men", "women", "mice", "data", "persons", "feet"}
)
_MONTHS = {name.lower() for name in calendar.month_name[1:] + calendar.month_abbr[1:]}
_MONTH_AND_YEAR = re.compile(rf" (?:{'|'.join(calendar.month_name[1:])}) \d{{4}}(?!\d)")
_YEAR_WORDS = frozenset(
    {"in", "since", "from", "until", "till", "to", "by", "during", "of", "before", "after"}
    | {"around", "circa", "c", "ca", "the", "this", "that", "these", "those"}
    | {"early", "mid", "late", "year", "years", "spring", "summer", "autumn", "fall"}
    | {"winter", "sept"}
    | _MONTHS
)
# a name and a comma before the number: "Jones, 2020", "Smith and Jones, 2020", "Smith et
# al., 2020" give the year of an author-year citation (#1424); a sentence opener ("However,")
# is no name, a capital word after one of `_PLACE_WORDS` is a place ("In Germany, 2020
# patients"), and one letter or a word after a number is a unit or a label ("2019 K, 2019
# Gy", "Table A, 2020"), so the count stays
_NAME_AND_COMMA = re.compile(
    r"(?<![\w'\u2019.-])(?<!\d\s)"
    r"(?P<name>[^\W\d_]{2,}(?:['\u2019-][^\W\d_]+)*|et al\.),\s+\Z"
)
_PLACE_WORDS = frozenset({"in", "at", "across", "throughout", "within", "near"})

# --- N4 trailing zeros -----------------------------------------------------------------------
# at most four digits after the point, not inside an identifier such as "arXiv:2401.17620",
# and not over a slash ("2.50/3" has no fraction reading, so it is left as printed) or in an
# exponent ("10^22.50", "10−42.50"); after a hyphen ("10-42.50") it is joined, and only a
# label's range reads it (`_trailing_zeros`)
_MONEY = tuple("$£€¥")
_MONEY_AFTER = re.compile(r"\s?[$£€¥]")  # "$12.50", "12.50 €": the voice says a price (#2657)
_TRAILING_ZERO = re.compile(
    r"(?<![\w.,/^])(?<![^\W\d_]:)(?<!\d\u2212)(?P<whole>\d{1,3}(?:,\d{3})*|\d+)\.(?P<fraction>\d{0,3}0)"
    r"(?![\w]|[.,/]\d)"
)
# a label's or a version's parts are whole numbers, its zeros too ("Section 3.10" is "3 point
# 10", #150): after a structural label word of the units step or a software name, maybe in
# brackets ("Eq. (2.10)"), or in a list of numbers after one. "level", "step" or "phase" in the
# same label list are followed by values too ("level 0.050"), so only the words that name a
# part of the text count, and a number with a whole part 0 or a fraction starting with 0 is a
# value. A list goes on through "and", "or" and "&", and through a comma only between numbers
# of one shape: "Section 2, 1.50 of the" holds a value. Software is told by a short written
# list, with its capitals, since "3.10" has the shape of a decimal; "R" is left out, a
# statistic's letter too.
# A range goes on as a list does, both its ends labels (#1380): a range dash N2 reads "to",
# the printed "to" or "through", or a range dash before a bracket ("Eqs. (2.10)–(3.10)"); a
# spaced hyphen or a minus is no range.
_LABEL_WORD = re.compile(r"(?<![\w.])(?P<word>[^\W\d_][\w.]*)\s+\(?\Z")
_LISTED_AFTER = re.compile(
    r"(?<![\w.])(?P<number>\d+(?:\.\d+)?)\)?"
    r"(?:(?P<comma>\s*,\s*)|\s*&\s*|,?\s+(?:and|or)\s+"
    r"|(?P<range>\s*[\u2013\u2012:-]\s*|\u2014|\s+(?:to|through)\s+))\(?\Z"
)
# from a run's first space, so a long run of spaces is tried once
_WORD_RANGE = re.compile(r"(?<!\s)\s+(?:to|through)\s+")
_BRACKET_RANGE = re.compile(r"(?<=[\d)])(?:\s*[\u2013\u2012]\s*|\u2014)(?=\()")
_STRUCTURAL = frozenset(
    {"section", "sections", "sec.", "secs.", "chapter", "chapters", "figure", "figures"}
    | {"fig.", "figs.", "table", "tables", "tab.", "tabs.", "equation", "equations", "eq."}
    | {"eqs.", "appendix", "appendices", "theorem", "theorems", "lemma", "lemmas", "page"}
    | {"pages", "part", "parts", "version", "versions"}
)
_SOFTWARE = frozenset(
    {"Python", "MATLAB", "Matlab", "Stata", "SPSS", "SAS", "Julia", "Java", "Perl", "Ruby"}
    | {"PHP", "Mplus", "JASP", "jamovi", "Octave", "Mathematica", "Ubuntu", "macOS"}
    | {"NumPy", "numpy", "SciPy", "scipy", "pandas", "PyTorch", "torch", "TensorFlow"}
    | {"tensorflow", "Django", "CUDA", "CMake", "GCC", "gcc", "Android", "iOS", "PostgreSQL"}
    | {"MySQL", "SQLite", "Kubernetes", "Docker", "Scala", "Kotlin", "Rust", "Clang"}
)
# "Python ≥3.10", "numpy>=1.20" (#3052)
_SOFTWARE_COMPARED = re.compile(
    r"(?<![\w.])(?P<word>[^\W\d_][\w.]*)\s?(?:[<>~=!]=|[<>=\u2264\u2265])\s?"
    r"(?:\d[\d.]*,\s?(?:[<>~=!]=|[<>=\u2264\u2265])\s?)?\Z"
)
_LONGEST_LIST = 8  # numbers looked back over, so a long list stays quick

# --- N5, N6 powers ---------------------------------------------------------------------------
# a number base glued after "Nx" too, which a second run finds after the x's words ("1x10^3"
# is "1 times 10^3" then); kept only where the units step reads that x (`_x_unread_before`).
# A braced or bracketed exponent's closing bracket counts as such a number: the x after
# "y^{12}" is read when this step reads it (#1906)
_AFTER_X = r"|(?<=[\d" + SUPERSCRIPTS + r"})][xX])|(?<=[\d" + SUPERSCRIPTS + r"})] [xX])"
_NUMBER_BEFORE_X = re.compile(r"[\d" + SUPERSCRIPTS + r"})] ?[xX]\Z")
_POWER_OF_TEN = re.compile(r"(?:(?<![\w.,^])" + _AFTER_X + r")(?P<base>10)(?P<exp>" + SUPER + ")")
_SIGNED_POWER = re.compile(
    r"(?:(?<![\w.,^])" + _AFTER_X + r")"
    r"(?P<base>\d+(?:\.\d+)?)(?P<exp>[⁺⁻][" + SUPERSCRIPTS + "]+)(?![⁺⁻^])"
)
# A chain of carets is left as printed, as German leaves it (#2187): print does not settle
# whether "10^2^3" is a tower, a power of a power or two powers glued together, and a first
# run that read one link would leave a power for a second run. So a number base is no base
# right after a caret ("2^3" in "x^2^3", "10^-2^3"), nor an exponent right before one; a
# letter after a caret still is ("e^x^2" is "e^x squared" on both runs).
_CARET = re.compile(
    r"(?:(?<![\w.,])|(?=\d)(?:" + _AFTER_X[1:] + r"))"
    r"(?!(?<=\^)\d|(?<=\^[+−-])\d)"
    r"(?P<base>\d+(?:\.\d+)?|[^\W\d_" + SUPERSCRIPTS + r"])"
    r"(?P<exp>\^(?:\{(?P<braced>[+\u2212-]?\d+)\}|\((?P<paren>[+\u2212-]?\d+)\)"
    # an exponent whose thousands are grouped as N10 groups them ("10^250 000 000", #210)
    # with a sign as a bare exponent takes it ("10^-250 000 000")
    r"|(?P<grouped>[+\u2212-]?"
    r"(?:\d{1,3}(?:[ \u00a0\u2009\u202f]\d{3}){2,}|\d{1,3}(?:[\u00a0\u2009\u202f]\d{3})+))"
    r"(?![ \u00a0\u2009\u202f]?\d)"
    r"|(?P<bare>[+\u2212-]?\d+)))"
    # nor before a letter glued on, unless the units step reads a unit there (`unit_glued`);
    # nor before a full stop with a letter or digit after it ("10^2.5", #67), but before one
    # that ends the sentence ("Take x^2.", #1354), nor before another caret (above)
    r"(?:(?![\w⁺⁻^]|\.\w)|(?P<unit>(?=[^\W\d_])))"
)
# not before a caret: "10−410^2" runs into a power, which a second run would read apart (#340)
_TIMES_TEN = re.compile(r"(?<=\d)\s*[×x]\s*(?P<base>10)(?P<exp>[\u2212-]\d{1,3})(?![\w.,⁺⁻^])")
# not after a number and a space or line break ("5 m²", "5\nm²" are units, the units step's,
# #445); a caret exponent before the space is no such number, since the caret rule may turn it
# into a word ("x^2 x⁶"). After "." or "," and a space it is read only where a second run
# finds no such sign there (`_after_sign`); a line break is no such space ("e.g.\nm²").
_LETTER_POWER = re.compile(
    r"(?<![\w/])(?<!(?<!\^)\d\s)(?P<base>[^\W\d_" + SUPERSCRIPTS + r"])(?P<exp>" + SUPER + r")"
    r"(?![\w" + SUPERSCRIPTS + "])"
)
# a letter's power before an equals sign is no note's number
_BEFORE_A_SIDE = re.compile(r"\s?=(?![=>])")
# a unit chain after a number ("2 m s⁻¹", "3 W m⁻²"): the units step reads it (#68, D-178)
# (the number is no caret exponent, and a unit is letters, not superscript digits: "x^2 x⁶x⁶")
_UNIT_CHAIN = re.compile(
    r"(?<![\w^.])\d+(?:\.\d+)?\s*(?:[^\W\d_"
    + SUPERSCRIPTS
    + r"]{1,3}["
    + SUPERSCRIPTS
    + r"⁺⁻]*[\s·⋅]+)+\Z"
)

# --- N7 ratios, N8 fractions -----------------------------------------------------------------
# not before a signed power, colon or hyphen ("3/3⁻⁴", "3/33:3", "3/33-53": no plain denominator);
# after a minus sign only where N1 reads it "minus" ("−1/2", "x/−1/2", not "5−1/2" or
# "(a)−1/2", #527), as a second run reads the fraction after "minus " (#304); after an arrow
# printed as two glyphs it is read, as a second run reads it after the one arrow ("←1/2");
# never after a caret, whose number is a power: "x^2/3" is "x squared/3" (#2673)
_FRACTION = re.compile(
    r"(?<![\w.,/:^*\u221a-])(?<!\^[\u2212-])(?<![\w.,)\]}]\u2212)(?<!-\n)(?P<n>\d{1,3})/(?P<d>\d{1,3})"
    r"(?![\w/:⁺⁻^-]|[.,]\d)"
)
_FRACTION_WORDS = {
    2: ("half", "halves"),
    3: ("third", "thirds"),
    4: ("quarter", "quarters"),
    5: ("fifth", "fifths"),
    6: ("sixth", "sixths"),
    7: ("seventh", "sevenths"),
    8: ("eighth", "eighths"),
    9: ("ninth", "ninths"),
    10: ("tenth", "tenths"),
}
# the words between the numbers of a fraction with no word for its denominator ("17 out of 20"),
# which the sentence cutter keeps whole (#482)
OUT_OF = "out of"
# a unit chain after a fraction this step read as words ("3 quarters s⁻¹", "1 half m s⁻¹"): on
# the first run the printed fraction ("3/4 s⁻¹") is a number before it, so the units step's
# power is left alone on both runs (#335, D-605); not after a longer number ("2.5 quarters",
# "1,003 halves"), whose fraction words are prose (#359)
_UNIT_CHAIN_AFTER_FRACTION = re.compile(
    r"(?<![\w^.,])\d{1,3} (?:"
    + "|".join(word for pair in _FRACTION_WORDS.values() for word in pair)
    + r")\s+(?:[^\W\d_"
    + SUPERSCRIPTS
    + r"]{1,3}["
    + SUPERSCRIPTS
    + r"⁺⁻]*[\s·⋅]+)*\Z"
)

# --- N9 dates (the ISO date's shape is `notation.iso_dates`) --------------------------------------
# a slash date (#131) takes the ISO date's year: four digits from 1500, no hyphen or other
# slash beside it ("03/12/2019-05/12/2019", "a/03/12/2019" and a path stay as printed), but
# an en dash, which the range rule reads "to" between two dates; its day and month may have
# one digit, as American print leaves out the leading zero ("3/12/2019", #1499)
_SLASH_DATE = re.compile(
    r"(?<![\w.,:/-])(?P<a>\d\d?)/(?P<b>\d\d?)/(?P<y>1[5-9]\d\d|20\d\d)(?![\w⁺⁻^/-]|[.,]\d)"
)
# the region whose order reads a slash date, and whether it puts the month first
_SLASH_ORDER = MappingProxyType({"US": True, "GB": False})
# a sign or its spoken word right before or after a slash date: "p = 03/12/2019" is no date
# to read, and a second run sees "p equals 03/12/2019"
_SIGNS_BESIDE = "=<>≤≥⩽⩾≦≧≠±∓≪≫"
# a dash, or the word "to" or "minus" a range dash or a minus sign is read with, joining a
# slash date to a number: a range, whose slash dates read all or none, so a second run never
# finds one read and one printed ("03/12/2019–05/12/2019 patients"); joined to a number that
# is no slash date ("03–05/12/2019", "03/12/2019–5") the date stays as printed
_DATE_JOIN = r"(?:\s*[‒–—−-]\s*|\s+(?:to|minus)\s+)"
_NUMBER_JOINED_BEFORE = re.compile(r"\d" + _DATE_JOIN + r"\Z")
_NUMBER_JOINED_AFTER = re.compile(_DATE_JOIN + r"\.?\d")
# slash dates separated by nothing but whitespace (a flattened table row) are one run too, as
# ISO dates in a row all read: the year before a later date is no number before it, and the
# row reads all or none, so an impossible date or a count after the last never leaves it half
# read (#1502); a ";" or "," between dates keeps them apart
_DATES_JOINED = re.compile(_DATE_JOIN + r"|\s+")
# a number right before a slash date: the rules read what it ends ("1/2" as "1 out of 2")
# otherwise before a number than before a word, so whether the date reads would depend on
# the run; in figures on both runs, it keeps the date as printed
# but a typed power is read in words before it ("x^2 03/02/2019")
_NUMBER_BEFORE_DATE = re.compile(r"(?<!\w\^)\d\s+\Z")

# --- N10 grouped digits ----------------------------------------------------------------------
_GROUPED = re.compile(
    r"(?<![\w.,])\d{1,3}(?:[ \u00a0\u2009\u202f]\d{3})+(?![\w]|[.,]\d|[ \u00a0\u2009\u202f]\d)"
)
_NARROW = re.compile(r"[\u00a0\u2009\u202f]")

# --- R1 Roman numerals -----------------------------------------------------------------------
_KEYWORDS = frozenset(
    {"war", "phase", "type", "class", "stage", "grade", "level", "tier", "part", "chapter"}
    | {"volume", "book", "section", "appendix", "study", "experiment", "trial", "table"}
    | {"figure"}
)
_PLURAL_KEYWORDS = {"studies": "study", "classes": "class", "wars": "war"}
# keywords printed short with a full stop, as the abbreviations step (#68) reads them in full:
# "Fig. II" must read "Figure 2" on the first run, not "Figure II" (#132)
_ABBREVIATED_KEYWORDS = {
    "fig": "figure",
    "figs": "figure",
    "tab": "table",
    "tabs": "table",
    "sec": "section",
    "secs": "section",
    "sect": "section",
    "sects": "section",
    "ch": "chapter",
    "chap": "chapter",
    "bk": "book",
    "exp": "experiment",
    "app": "appendix",
}
_LIST_JOINT = r"(?:" + RUN_SEP + r"|,\s*|\s+(?:and|or|&|to|through)\s+)"
# a full stop between a numeral and a slash, a comma or a lower-case list word, where the next
# numeral has a full stop too, as "Chapters I. and II." prints a list: it goes with the
# numeral's reading, as before a dash (#2089). A numeral after the joint with no full stop of
# its own is no such list: "In Chapter I., I argue" keeps its pronoun
_STOP_LIST = r"\.(?=" + _LIST_JOINT + ROMAN + r"\.(?!\w))"
# a comma, or a list word, between a run's last two numerals
_COMMA_JOINT = re.compile(r",\s*")
_WORD_JOINT = re.compile(r"\s+(?:and|or|&)\s+")
_ROMAN_RUN = re.compile(
    r"(?:\b(?P<keyword>[A-Za-z]+)(?P<dot>\.)?(?(dot)\s*|\s+)"
    # "§II-D" as "Section II-D"; "§§" is the short forms' before a digit
    r"|(?<!§)(?<!§\s)(?P<sign>§)\s?)(?P<run>"
    + ROMAN
    + r"(?:(?:"
    + STOP_DASH  # "Chapters I. — II.", read as "Chapters I — II" (#1300)
    + r"|"
    + _STOP_LIST
    + r")?"
    + _LIST_JOINT
    + ROMAN
    # a power after it is the powers rule's: "Phase II⁻⁴", "Phase I²" (later "I squared")
    + r")*)(?![\w⁺⁻]|\s+(?:squared|cubed|to the power of)\b)"
)

_SECTIONS_AFTER = re.compile(
    r"\.\d{1,3}(?P<dash>\s?[\u2012\u2013]\s?|\u2014)(?=\d{1,3}(?!\d|\.\d))"
)


class NumbersStep(TextStep):
    """Read the numbers the voice gets wrong; one edit per number or sign."""

    id = "numbers"
    languages = ("en", "de")
    category = Category.NUMBERS_AND_UNITS
    stage = Stage.INLINE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return self.examine(document, context).edits

    def examine(self, document: Document, context: StepContext) -> Findings:
        german = context.language.split("-", 1)[0].lower() == "de"

        # a page pair is a page reference only where the document cites two editions (D-812)
        signal = edition_signal(document)
        language = context.language.split("-", 1)[0].lower()

        def editions(read: str) -> list[Candidate]:
            return edition_readings(read, language, signal)

        raised = raised_exponents(document)
        note = footnote_word(context.footnote_hint, context.language)  # "Anmerkung 1. Grad"
        edits = []
        doubts: list[Doubt] = []
        for view in second_run(self.id, document, context).blocks():
            index, printed = view.index, view.block.text
            if not printed:
                continue
            unread = view.cut()
            spans = [
                (start, end)
                for start, end in raised.get(index, ())
                if not any(s < end and start < e for s, e in unread)
            ]
            text = as_superscripts(printed, spans)  # as printed (#576, #589)
            view = view.standing_in(text)

            def made(
                forced: Mapping[tuple[int, int], bool] | None,
                spots: dict[tuple[int, int], bool] | None = None,
                view: BlockView = view,
                printed: str = printed,
                text: str = text,
                spans: list[tuple[int, int]] = spans,
            ) -> list[Candidate]:
                def base(read: str) -> list[Candidate]:  # German rules: numbers_de.py
                    if german:
                        return find_numbers_de(
                            read, forced=forced, spots=spots, editions=signal, footnote=note
                        )
                    return find_numbers(
                        read, context.language, forced=forced, spots=spots, editions=signal
                    )

                found = _placed(view, base, self.id)
                # A closing bracket normally rules out a unary minus. A citation
                # removed after an arrow leaves the minus beside the arrow instead.
                if not german and re.search(r"[])]\s*[−‒]", view.read):
                    past = view.through("minus")
                    if past.read != view.read:
                        found = pick([*found, *_placed(past, _minus_signs, self.id)])
                if signal:
                    # a page pair after a removed link is read as after what stands before it
                    found = pick([*_placed(view.through("editions"), editions, self.id), *found])
                return found + _written(printed, text, spans, found, context.language)

            spots: dict[tuple[int, int], bool] = {}
            found = made(None, spots)
            if spots:
                found, unsure = self._with_doubts(view, spots, found, made, context, german)
                doubts += unsure
            edits += to_edits(index, found, self.id)
        return Findings(edits, tuple(doubts))

    def _with_doubts(
        self,
        view: BlockView,
        spots: Mapping[tuple[int, int], bool],
        found: list[Candidate],
        made: Callable[[Mapping[tuple[int, int], bool]], list[Candidate]],
        context: StepContext,
        german: bool,
    ) -> tuple[list[Candidate], list[Doubt]]:
        """A block's candidates under the context's choices, and its doubts: one for each
        number of `spots` (its place in the text read: whether the rule counts it) that one
        reading edits and the other leaves as printed. English edits a count ("2,019") and
        leaves a year, German edits a year ("19 hundert 87") and leaves a count: the number
        is a doubt where that edit is among the block's edits when every such number is read
        so and no edit touches it when each is read the other way. `found` are the rule's own
        candidates and `made` those with numbers forced to a count (True) or a year (False).

        Where the two readings differ in anything but those edits (another rule's edit
        gives way to one), the block raises no doubt and the rule decides: no edit outside a
        doubt's span may hang on its choice."""
        years = made(dict.fromkeys(spots, False))
        counts = made(dict.fromkeys(spots, True))
        edited, printed = (years, counts) if german else (counts, years)
        unsure: dict[tuple[int, int], tuple[Doubt, Candidate]] = {}
        as_edited = {c.start: c for c in edited}
        as_printed = {c.start for c in printed}
        for at, counted in spots.items():
            start, end = view.printed_span(*at)
            said = as_edited.get(start)
            if said is None or said.end != end or start in as_printed:
                continue  # another rule reads the number, or its reading is cut in pieces
            span = Span(view.index, start, end)
            if german:
                options = (Option(_YEAR, f'a year, read as "{said.replacement}"'), _COUNT_OPTION)
            else:
                options = (_YEAR_OPTION, Option(_COUNT, f'a count, read as "{said.replacement}"'))
            rule = _COUNT if counted else _YEAR
            doubt = Doubt(
                doubt_id(self.id, _DOUBT, span),
                self.id,
                _DOUBT,
                span,
                _DOUBT_QUESTION,
                options,
                rule,
            )
            unsure[at] = (doubt, said)
        apart = {c for _, c in unsure.values()}
        rest = [c for c in edited if c not in apart]
        if len(rest) != len(printed) or set(rest) != set(printed):
            return found, []
        forced = {
            at: option == _COUNT
            for at, (doubt, _) in unsure.items()
            if (option := context.chosen(doubt.id)) is not None
            and doubt.offers(option)
            and option != doubt.rule
        }
        if forced:
            found = made({**spots, **forced})
        return found, [doubt for doubt, _ in unsure.values()]


def _placed(view: BlockView, rules: Callable[[str], list[Candidate]], step: str) -> list[Candidate]:
    """The candidates `rules` find in the text `view` reads, on the printed text, each in
    its pieces."""
    return [
        Candidate(edit.span.start, edit.span.end, edit.replacement, edit.reason)
        for edit in view.edits(lambda read: to_edits(view.index, rules(read), step))
    ]


def _written(
    printed: str, text: str, raised: list[tuple[int, int]], found: list[Candidate], language: str
) -> list[Candidate]:
    """A raised exponent that no step reads is written in
    superscript characters, as it is printed ("2⁸", "(I − P)⁻⁰"): its raise is in no run of
    the script, and "28" is another number, which a second run may read so ("2⁸K" is no
    "28 thousand"). The voice reads it as it reads it printed so (#576, #589)."""
    taken = [(c.start, c.end) for c in found]
    left = [(s, e) for s, e in raised if not any(a < e and s < b for a, b in taken)]
    for step in ("units", "statistics", "abbreviations"):
        if not left:
            break
        taken = [(r.start, r.end) for r in readings_of(step, text, language)]
        left = [(s, e) for s, e in left if not any(a < e and s < b for a, b in taken)]
    return [
        Candidate(
            start,
            end,
            text[start:end],
            f'raised "{printed[start:end]}" written as printed, "{text[start:end]}"',
        )
        for start, end in left
    ]


def find_readings(text: str, language: str) -> list[Reading]:
    """The step's readings in `text`, one per edit it makes in a paragraph of it, in text
    order (#1114): the English or German rules its edits come from, on the printed text."""
    german = language.split("-", 1)[0].lower() == "de"
    found = find_numbers_de(text) if german else find_numbers(text, language)
    return [Reading(c.start, c.end, c.replacement, NumbersStep.category) for c in found]


def words(language: str) -> Words:
    """The words the step says that other steps must know (#1114, #1193): what a slash
    between numbers, a minus sign and a power read, its readings of more than one word, and
    the month names of its dates."""
    if language.split("-", 1)[0].lower() == "de":
        return Words(
            signs=MappingProxyType({"\u2212": "minus", "^": "hoch"}),
            joined=frozenset({"hoch minus", *FRACTIONS_OF_ONE}),
            months=tuple(MONTHS),
        )
    return Words(
        signs=MappingProxyType({"/": OUT_OF, "\u2212": "minus", "^": "to the power of"}),
        joined=frozenset({"to the power of", "to the power of minus"}),
        months=tuple(calendar.month_name[1:]),
    )


def find_numbers(
    text: str,
    language: str = "en",
    *,
    forced: Mapping[tuple[int, int], bool] | None = None,
    spots: dict[tuple[int, int], bool] | None = None,
    editions: bool = False,
) -> list[Candidate]:
    """The number edits for one block's text, without overlap, in text order; `language` is
    the job's whole tag, whose region alone orders a slash date (#131).

    `forced` and `spots` are the step's own, for its doubts (`_counts`); the readings other
    steps ask for pass neither, so no choice ever reaches them (#1654). Nor do they pass
    `editions`, the document's edition signal, which the step knows (#2094).

    Rules come most specific first, so a date is not also read as a range and a power's
    minus is not also read as a minus sign.
    """
    stops = _glued_stops(text)
    if stops:
        return _as_after_a_space(text, stops, language, forced, spots, editions)
    plain = fold(text)
    ranges = english_ranges(text, _unit_glued_at(text))
    dates = _iso_dates(text)
    found_arrows = arrows(text)
    # A slash date sees the arrow as a second run will. Its shaft in "⇐=" or
    # "←−" is no comparison or minus sign. as_one_arrow preserves the date's offsets.
    date_text = as_one_arrow(text, found_arrows) if found_arrows else text
    slash_dates = _slash_dates(date_text, region_of(language))
    fractions = _fractions(text)
    # the "x" after a fraction that this step reads "times" is read by the rules that ask
    # whether the units step reads an x, as a second run finds "times" there (#1903)
    fraction_xs = _xs_read_after_fractions(text, fractions)
    # ... and so is the "x" after an ISO date it reads (#2519)
    date_xs = _xs_read_after_dates(text, dates)
    # ... and the "x" after a Roman numeral it reads as a number (#2532), whose ratio or power
    # glued after it those rules find only with a number before the x, as a second run has it
    romans = _unjoined(text, [*_roman_numerals(plain, text), *rulers_en(plain)], _SECTIONS_AFTER)
    roman_xs = _xs_read_after_romans(text, romans)
    numbered = _numbers_for_numerals(text, [numeral for numeral, _ in roman_xs])
    numbered_plain = plain if numbered == text else fold(numbered)
    # ... and so is the "x" after a power it reads in words ending in a number (#1906); a
    # power glued after such an x is read only then, so the powers are found again until no
    # new x is ("x¹ x10^3 x 3")
    power_xs: list[tuple[Candidate, Candidate]] = []
    while True:
        borrowed = (*date_xs, *roman_xs, *fraction_xs, *power_xs)
        x_read = _x_read_or_borrowed(numbered, [x for _, x in borrowed])
        powers = _unjoined(text, _powers(numbered, numbered_plain, x_read), POWER_RANGE)
        read_powers = set(powers)
        ratio_colons = ratios(numbered, x_read)
        found = pick(
            [
                *numbered_maths(text, "en"),
                *numbered_names(text, "en"),
                *reactions(text, "en"),
                *found_arrows,
                *signs_read(text),
                *primes_read(text, "en"),
                *scales_of_ten(text, "en"),
                *running_times(text, "en"),
                *time_signatures(text, "en"),
                *fractions_with_units(text, language),
                *per_body_surface(text, language),
                *rates_by_area(text, language),
                *lab_amounts(text, "en"),
                *paired_amounts(text, "en"),
                *short_amounts_en(text),
                *verse_candidates(text, "en"),
                *decimal_scores(text, "en"),
                *bracket_ranges(text, RANGE_TO_EN),
                *measure_ranges(text, "en"),
                *typed_powers(text, "en"),
                *_numeral_sections(text, romans),
                *fraction_powers(text, "en", words("en").signs["^"]),
                *list_dots(text, "en"),
                *mixed_with_units(text, "en"),
                *part_numbers(text, "en"),
                *e_numbers(text, "en", "times", words("en").signs["^"], RANGE_TO_EN),
                *dates,
                *slash_dates,
                *day_pairs(text),
                *road_directions(text),
                *amounts_of_a_day(text, "en"),
                *formula_amounts(text, "en"),
                *function_classes(text, "en"),
                *months_of_a_year(text, "en"),
                *fine_prices_en(text),
                *romans,
                *_grouped_digits(text),
                *powers,
                *_minus_signs(text),
                *dash_minuses(text),
                *ranges,
                *_trailing_zeros(text, _range_joins(text, [*ranges, *ratio_colons])),
                *_counts(text, forced, spots, editions),
                *ratio_colons,
                *fractions,
            ]
        )
        seen = {x.start for _, x in power_xs}
        more = [
            (power, x)
            for power, x in _xs_read_after_powers(text, [c for c in found if c in read_powers])
            if x.start not in seen
        ]
        if not more:
            break
        power_xs += more
    # a range glued to a word's full stop is left whole, for the citations step (#1807)
    glued = sorted(
        phone_numbers(text) + glued_to_a_word(text, "en") + unsaid_unit_powers(text, "en")
    )
    found = outside_glued_runs(found, glued)
    kept = set(found)
    xs = [x for c, x in (*date_xs, *roman_xs, *fraction_xs, *power_xs) if c in kept]
    return pick(
        [
            # first: such a unit's power is read with it ("x3:3 m^2"), not by the rules above
            *_units_after_ratios(text, found, xs),
            *found,
            *tildes_read_after(text, found, "en"),
            *xs,
        ]
    )


_STOP_BEFORE_NUMBER = re.compile(r"(?<=[^\W\d_]\.)(?=\d)")


def _glued_stops(text: str) -> list[int]:
    """Where a number stands glued to the full stop of an abbreviation the abbreviations step
    reads in full: "ca.10⁸" is "circa 10⁸" to a second run, as "ca. 10⁸" is."""
    return [
        found.start()
        for found in _STOP_BEFORE_NUMBER.finditer(text)
        if read_in_full_to(text, found.start(), "en")
    ]


def _as_after_a_space(
    text: str,
    stops: list[int],
    language: str,
    forced: Mapping[tuple[int, int], bool] | None,
    spots: dict[tuple[int, int], bool] | None,
    editions: bool,
) -> list[Candidate]:
    """The number edits of `text` as if a space stood at each of `stops`, so that a number
    glued to an abbreviation reads as after "ca. " on the first run too (#2626)."""
    pieces = [text[start:end] for start, end in pairwise([0, *stops, len(text)])]
    spaces = [stop + before for before, stop in enumerate(stops)]  # where they stand then

    def there(at: int) -> int:
        return at + bisect.bisect_right(stops, at)

    def back(at: int) -> int:
        return at - bisect.bisect_left(spaces, at)

    moved = {(there(a), there(b - 1) + 1): said for (a, b), said in (forced or {}).items()}
    seen: dict[tuple[int, int], bool] = {}
    found = find_numbers(" ".join(pieces), language, forced=moved, spots=seen, editions=editions)
    if spots is not None:
        spots.update({(back(a), back(b)): said for (a, b), said in seen.items()})
    return [replace(c, start=back(c.start), end=back(c.end)) for c in found]


# a ratio right after an "x", glued or after one space, up to its second number's end
_RATIO_AFTER_X = re.compile(r" ?\d[\d.,]*(?P<colon>:)\d+(?:[.,]\d+)*")


def _units_after_ratios(
    printed: str, found: Sequence[Candidate], xs: Sequence[Candidate]
) -> list[Candidate]:
    """The units step's reading of a unit after a ratio by an "x" that this step reads with
    that step's words (`xs`), where that step leaves the unit since it reads no such x: a
    second run finds "3 out of 3 times 3 to 3 mg" and reads the unit there, so this run does
    too (#2563). Only a window after each x is looked at. Borrowing the units step's words is
    bound by "A step that proposes another step's reading" in `readings.py`."""
    colons = {c.start for c in found if printed[c.start : c.end] == ":"}
    units = []
    for x in xs:
        ratio = _RATIO_AFTER_X.match(printed, x.end)
        if ratio is None or ratio.start("colon") not in colons:
            continue
        lead = f"1 {x.replacement.strip()} "
        after = printed[x.end : x.end + WINDOW]
        shift = x.end + len(after) - len(after.lstrip(" ")) - len(lead)
        read = first_from(readings_of("units", lead + after.lstrip(" "), "en"), ratio.end() - shift)
        if read is None or read.start + shift > ratio.end() + 1:
            continue
        start, end = read.start + shift, read.end + shift
        if holding(readings_of("units", printed, "en"), start) is not None:
            continue
        reason = f'"{printed[start:end]}" after a ratio read in words read as "{read.words}"'
        units.append(Candidate(start, end, read.words, reason))
    return units


# a number joined to the next or the last one by a dash, colon or slash, by a space, or by
# the "to" or "minus" this step reads a range, ratio or figure dash with, or by nothing at
# all ("10⁶3")
_JOINED_AFTER = re.compile(r"\s*[\u2013\u2014\u2012:/-]\s*\.?\d|\.?\d|\s\d|\s+(?:to|minus)\s+\.?\d")
_JOINED_BEFORE = re.compile(r"\d\s*(?:[\u2013\u2014\u2012:/-]|\sto\s)\s*\Z|\d\s\Z")


def _joined_before(text: str, at: int) -> bool:
    return bool(_JOINED_BEFORE.search(text, max(0, at - WINDOW), at))


def _unjoined(
    text: str, candidates: list[Candidate], range_after: re.Pattern[str] | None = None
) -> list[Candidate]:
    """The candidates whose number stands on its own.

    These rules write digits next to words ("2 point 5 0", "Phase 3", "of 4"). Where the
    printed number is joined to another one ("3:2.50", "Phase I 395", "10⁻⁴–5"), that new
    reading would join differently on a second run, so such a number is left as printed:
    the step proposes nothing that a second run would change again. A dash that
    `range_after` reads as a range joins nothing: it is read "to" in the same run.
    """
    return [
        c
        for c in candidates
        if (
            not _JOINED_AFTER.match(text, c.end)
            or (range_after is not None and range_after.match(text, c.end))
        )
        and not _joined_before(text, c.start)
    ]


def _iso_dates(text: str) -> list[Candidate]:
    found = []
    for match in iso_dates(text, "en"):
        year, month, day = int(match["y"]), int(match["m"]), int(match["d"])
        words = f"{day} {calendar.month_name[month]} {year}"
        if text[match.end() : match.end() + 1] == ":" and _ratio_after(words, text, match.end()):
            continue  # "1999-02-01:3": "1 February 1999:3" would be a ratio next time (#1053)
        if unit_follows(text, match.end(), "en") and _unit_read_after_year(
            words, text, match.end()
        ):
            continue  # "2019-03-12 W": "12 March 2019 W" would be "2019 watts" next time (#2057)
        found.append(Candidate(*match.span(), words, f'date "{match.group()}" read as "{words}"'))
    return found


def _xs_read_after_dates(printed: str, dates: list[Candidate]) -> list[tuple[Candidate, Candidate]]:
    """The units step's "times" for an "x" between an ISO date this step reads and a number,
    which the units step leaves after the date's hyphen ("2019-12-03 x 3"): a second run sees
    the year before it and reads it ("3 December 2019 times 3"), so this run does too, with
    the units step's words (#1500), as "2019-12-03 × 3" reads. Only a window after each date
    is looked at. Borrowing the units step's words is bound by "A step that proposes another
    step's reading" in `readings.py`. Each x comes with its date, as it is read only where
    that is."""
    xs = []
    for c in dates:
        x = _x_borrowed(printed, c.end, c.replacement, "a date")
        if x is not None:
            xs.append((c, x))
    return xs


def _xs_read_after_romans(
    printed: str, numerals: list[Candidate]
) -> list[tuple[Candidate, Candidate]]:
    """The units step's "times" for an "x" between a Roman numeral this step reads as a
    number and a number, which the units step leaves after a letter ("Phase I x 3"): a second
    run sees the number before it and reads it ("Phase 1 times 3"), so this run does too, as
    `_xs_read_after_dates` reads a date's x (#2532). The units step is asked over a window
    before the numeral read as this step reads its run, as a second run sees it ("Phase 1 and
    2 x 3" for "Phase I/II x 3"). Borrowing the units step's words is bound by "A step that
    proposes another step's reading" in `readings.py`. Each x comes with its numeral, as it
    is read only where that is."""
    xs = []
    for index, c in enumerate(numerals):
        if not c.replacement.isdigit() or not _X_AFTER.match(printed, c.end):
            continue  # the "and" or "to" between two numerals of a run, or no x after it
        start = max(0, c.start - WINDOW)
        run = index
        while run > 0 and numerals[run - 1].start >= start:
            run -= 1  # the numerals and joins of the window, a bounded look back
        lead: list[str] = []
        at = start
        for read in numerals[run : index + 1]:
            lead += [printed[at : read.start], read.replacement]
            at = read.end
        x = _x_borrowed(printed, c.end, "".join(lead), "a Roman numeral")
        if x is not None:
            xs.append((c, x))
    return xs


def _numbers_for_numerals(text: str, numerals: list[Candidate]) -> str:
    """`text` with the last letter of each of these Roman numerals replaced by the last digit
    of its number ("Phase 1 x3:3" for "Phase I x3:3"): the same length, so whatever is found
    in it stands where it is printed. The ratio and power rules look for a number before an
    "x" a ratio or power is glued after; a second run finds it there."""
    if not numerals:
        return text
    chars = list(text)
    for numeral in numerals:
        chars[numeral.end - 1] = numeral.replacement[-1]
    return "".join(chars)


def _xs_read_after_fractions(
    printed: str, fractions: list[Candidate]
) -> list[tuple[Candidate, Candidate]]:
    """The units step's "times" for an "x" between a fraction this step reads in words and a
    number, which the units step leaves after a number glued to a slash ("17/20 x 3"): a
    second run reads it after "17 out of 20", so this run does too, as "17/20 × 3" and
    "17 x 3" read (#1903). A fraction read with a word for its denominator ("1/2 x 3", "1
    half") reads it alike, so the units step is asked how it reads the x after the printed
    denominator standing alone, as "out of" leaves it. Borrowing the units step's words is
    bound by "A step that proposes another step's reading" in `readings.py`. Each x comes
    with its fraction, as it is read only where that is."""
    xs = []
    for c in fractions:
        denominator = _DIGITS.match(printed, c.start + 1)  # both readings start at the slash
        if denominator is None:
            continue
        x = _x_borrowed(printed, denominator.end(), denominator.group(), "a fraction")
        if x is not None:
            xs.append((c, x))
    return xs


def _xs_read_after_powers(
    printed: str, powers: list[Candidate]
) -> list[tuple[Candidate, Candidate]]:
    """The units step's "times" for an "x" between a power this step reads in words ending
    in a number ("to the power of 1") and a number, which the units step leaves after a
    letter's power ("x¹ x 3") or one in braces ("y^{12} x 3"): a second run reads it after
    "to the power of 1", so this run does too, as "2^4 x1" and "10² x 3" read (#1906). The
    units step is asked over the power's words and a window after it, as `_xs_read_after_dates`
    asks over a date's; a power read "squared" leaves the x as printed on both runs ("x² x1").
    A comma and digits glued after the power make one number with its last for a second run
    ("y¹,1 x 3" is "… to the power of 1,1 times 3" then), so the x after them is asked about
    with them (#2145). Borrowing the units step's words is bound by "A step that proposes
    another step's reading" in `readings.py`. Each x comes with its power, as it is read only
    where that is."""
    xs = []
    for c in powers:
        groups = _COMMA_DIGITS.match(printed, c.end)
        end = groups.end() if groups is not None else c.end
        if _X_BEFORE_A_NUMBER.match(printed, end) is None:
            # "= 10³x": no number after the x, which the units step judges itself on both
            # runs, by what stands before the power's base (#2073)
            continue
        x = _x_borrowed(printed, end, c.replacement + printed[c.end : end], "a power")
        if x is not None:
            xs.append((c, x))
    return xs


_DIGITS = re.compile(r"\d+")
_COMMA_DIGITS = re.compile(r"(?:,\d+)+")
# an "x" right after a power, glued or after one space, before a number, glued or after one
# space (#1906)
_X_BEFORE_A_NUMBER = re.compile(r" ?[xX] ?\d")


def _x_borrowed(printed: str, end: int, lead: str, what: str) -> Candidate | None:
    """The units step's reading of an "x" right after `end`, glued or after one space, where
    it leaves that x as printed but reads it once `lead` stands in place of the printed text
    before `end`; only a window after `end` is looked at."""
    at = end + 1 if printed[end : end + 1] == " " else end
    if printed[at : at + 1] not in ("x", "X"):
        return None
    if holding(readings_of("units", printed, "en"), at) is not None:
        return None  # read by the units step already
    around = lead + printed[end : end + WINDOW]
    shifted = len(lead) + at - end
    read = holding(readings_of("units", around, "en"), shifted)
    if read is None or (read.start, read.end) != (shifted, shifted + 1):
        return None
    reason = f'"{printed[at]}" after {what} read in words read as "{read.words.strip()}"'
    return Candidate(at, at + 1, read.words, reason)


def _slash_dates(text: str, region: str) -> list[Candidate]:
    month_first = _SLASH_ORDER.get(region)
    if month_first is None or "/" not in text:
        return []  # plain "en", another region: the order is unknown, so as printed (D-188)
    matches = list(_SLASH_DATE.finditer(text))
    runs: list[list[re.Match[str]]] = []  # dates joined into a range or a row, one run each
    for match in matches:
        if runs and _DATES_JOINED.fullmatch(text, runs[-1][-1].end(), match.start()):
            runs[-1].append(match)
        else:
            runs.append([match])
    found = []
    for run in runs:
        start, end = run[0].start(), run[-1].end()
        if _NUMBER_JOINED_BEFORE.search(text, max(0, start - WINDOW), start):
            continue
        if _NUMBER_JOINED_AFTER.match(text, end):
            continue
        said = [
            _slash_date_words(text, match, month_first, opens_run=match is run[0]) for match in run
        ]
        if None in said:
            continue
        spoken = [str(words) for words in said]
        # the run's first date only: a later one stands after a date and a join it reads with
        if _read_otherwise_before(spoken[0], text, start, run[0].end()):
            continue
        order = "month" if month_first else "day"
        for match, words in zip(run, spoken, strict=True):
            reason = (
                f'slash date "{match.group()}" read {order} first, as en-{region}, as "{words}"'
            )
            found.append(Candidate(*match.span(), words, reason))
    return found


def _slash_date_words(
    text: str, match: re.Match[str], month_first: bool, *, opens_run: bool
) -> str | None:
    """The words a slash date reads as, or None where it stays as printed: no date in the
    region's order, a sign beside it, a number before the date that `opens_run`, or a year a
    second run would read on."""
    first, second, year = int(match["a"]), int(match["b"]), int(match["y"])
    month, day = (first, second) if month_first else (second, first)
    if not 1 <= month <= 12 or not 1 <= day <= calendar.monthrange(year, month)[1]:
        return None  # "13/13/2019", "29/02/2019": no date
    before, after = _signs_beside()
    window = text_before(text, match.start())
    if not opens_run:  # a figure dash between two dates is their range's, no minus sign (#2967)
        window = window.rstrip().removesuffix("\u2012")
    if before.search(window) or after.match(text, match.end()):
        return None
    if opens_run and _NUMBER_BEFORE_DATE.search(window):
        return None
    name = calendar.month_name[month]
    words = f"{name} {day}, {year}" if month_first else f"{day} {name} {year}"
    return None if _read_on_after(words, text, match.end()) else words


def _read_otherwise_before(words: str, text: str, start: int, end: int) -> bool:
    """True if the rules here read what stands before the slash date otherwise once it reads
    as `words`, as a second run sees it: a number or numeral before a number is joined to it
    and left as printed, before a month name it is read ("Phase I 03/02/2019" would read
    "Phase 1 March 2, 2019" next time). Only a window before `start` is read, by the rules
    without slash dates, so the look never comes back here."""
    before = text_before(text, start)

    def read(after: str) -> list[tuple[int, int, str]]:
        found = find_numbers(before + after, "en")
        return [(c.start, c.end, c.replacement) for c in found if c.start < len(before)]

    return read(text[start:end]) != read(words)


@cache
def _signs_beside() -> tuple[re.Pattern[str], re.Pattern[str]]:
    """A comparison or equals sign, or the statistics step's word for one, right before and
    right after a slash date; before it a minus sign too, or this step's word for one, since
    the minus rule reads "minus" there only before a number ("−03/12/2019")."""
    said = sorted(set(words_of("statistics", "en").signs.values()), key=len, reverse=True)
    spoken = "|".join(map(re.escape, said))
    minus = re.escape(words("en").signs["−"])
    return (
        re.compile(rf"(?:[{_SIGNS_BESIDE}−‒]|(?<!\w)(?:{spoken}|{minus}))\s*\Z", re.IGNORECASE),
        re.compile(rf"\s*(?:[{_SIGNS_BESIDE}]|(?:{spoken})(?!\w))", re.IGNORECASE),
    )


@cache
def _times_after() -> re.Pattern[str]:
    # "x" too: the units step may read it "times" before a number on a second run
    said = re.escape(words_of("units", "en").signs["\u00d7"])
    return re.compile(rf"\s*(?:[xX\u00d7]|{said}\b)\s*\.?\d")


def _tail_after(text: str, end: int) -> str:
    """The window after a date ending at `end`, with any standalone reading the units step
    already makes on this run ("°C" -> "degrees Celsius", #2382) replaced by its words, as
    a second run sees it."""
    tail = text[end : end + WINDOW]
    already = first_from(readings_of("units", tail, "en"), 0)
    if already is not None and not tail[: already.start].strip():
        return tail[: already.start] + already.words + tail[already.end :]
    return tail


def _read_on_after(words: str, text: str, end: int) -> bool:
    """True if a second run, seeing `words` where the slash date ending at `end` was, reads
    their year with what follows: as a count ("March 12, 2019 patients" would read
    "2,019 patients"), before a unit the units step reads ("3 December 2019 kg" would read
    "kilograms"), before a times sign or "x" and a number, or as a ratio ("3 December
    2019:3"). Only a window after `end` is read."""
    if _times_after().match(text, end):
        return True
    year = len(words) - 4
    around = words + _tail_after(text, end)
    if any(c.start == year for c in _counts(around)):
        return True
    if _unit_read_after_year(words, text, end):
        return True
    return text[end : end + 1] == ":" and _ratio_after(words, text, end)


def _unit_read_after_year(words: str, text: str, end: int) -> bool:
    """True if a unit follows the date ending at `end`, as the units step reads one after the
    year alone that `words`, the date's reading, end in. After the year of a written-out date
    that step reads none (#2199), but the date stays as printed before a unit all the same
    (#2057). Only a window after `end` is read."""
    year = words[-4:]
    around = year + _tail_after(text, end)
    return any(
        unit.end > len(year) and not around[len(year) : max(unit.start, len(year))].strip()
        for unit in readings_of("units", around, "en")
    )


def _ratio_after(words: str, text: str, end: int) -> bool:
    """True if `ratios` reads the colon at `end` once what ends there is read as `words`, as
    a second run sees it. Only a window after `end` is looked at (linear on long blocks)."""
    around = words + text[end : end + WINDOW]
    return any(c.start == len(words) for c in ratios(around, _x_read))


def _ends_in_pronoun(parts: Sequence[re.Match[str]], run: str, plural: bool) -> bool:
    """True if the lone "I" that ends a Roman run is the pronoun: after a comma ("In Part II, I
    show"), and after a list word where the keyword is singular ("As in Chapter I and I
    think"; "Phases II and I differ" is a list) (#2241). A falling list that ends in a comma
    and "I" keeps its letter: a letter can be understood, a wrong number cannot (D-57)."""
    if len(parts) < 2 or parts[-1]["numeral"] != "I" or not parts[-2]["numeral"]:
        return False
    if parts[-2].group().endswith("."):
        return False  # "Chapters II., I.": a list printed with a full stop after each numeral
    joint = run[parts[-2].end() : parts[-1].start()]
    return _COMMA_JOINT.fullmatch(joint) is not None or (
        not plural and _WORD_JOINT.fullmatch(joint) is not None
    )


def _roman_numerals(plain: str, text: str) -> list[Candidate]:
    found = []
    for match in _ROMAN_RUN.finditer(plain):
        keyword = match["keyword"] or match["sign"]
        if match["sign"]:
            plural = False
        elif match["dot"]:
            if keyword.lower() not in _ABBREVIATED_KEYWORDS:
                continue  # "the end. II": a sentence end, not a short keyword
            plural = keyword.lower().endswith("s")
            keyword += "."
        else:
            base = keyword.lower()
            base = _PLURAL_KEYWORDS.get(base, base[:-1] if base.endswith("s") else base)
            plural = keyword.lower() not in _KEYWORDS
            if (
                plural
                and base not in _KEYWORDS
                and not numbers_things(plain, keyword, match.span("run"), "en")
            ):
                continue
        offset = match.start("run")
        parts = list(ROMAN_PART.finditer(match["run"]))
        if not all(roman_value(p["numeral"]) for p in parts if p["numeral"]):
            continue  # "Type IIX": not a numeral, so nothing in the run is read as one
        read = dash_run_read(parts, plain, match.end("run"), "en")
        if not read:
            continue  # "Chapters III — II": no range, so the run is left as printed whole
        if read == len(parts) and _ends_in_pronoun(parts, match["run"], plural):
            read -= 1
        parts = parts[:read]  # "Chapter II — I argue": the run ends before the dash
        if match["run"][: parts[-1].end("numeral")] == "I" and keyword[0].islower():
            continue  # "the part I think": a lone "I" after a lowercase word is the pronoun
        found += roman_candidates(parts, offset, keyword, " and ", " to ")
    return found


def _numeral_sections(text: str, romans: list[Candidate]) -> list[Candidate]:
    """The dash of "chapters II.5\u20137", whose numeral is read "2": "2.5 to 7" (#3052)."""
    found = []
    for roman in romans:
        sections = _SECTIONS_AFTER.match(text, roman.end)
        if sections is not None:
            start, end = sections.span("dash")
            reason = range_reason(text, start, end, RANGE_TO_EN)
            found.append(Candidate(start, end, f" {RANGE_TO_EN} ", reason))
    return found


def _whole_thousands(text: str, start: int, groups: list[str]) -> bool:
    """True for "10 000" with one plain space: "000" is no number of its own, so the two are
    one, but after a label ("Table 2 000") or a number ("5 10 000"), where a cell or a code
    may stand (#2830)."""
    if groups[1] != "000" or groups[0].startswith("0"):
        return False
    before = text_before(text, start)
    label = _LABEL_WORD.search(before)
    if label is not None and label["word"].lower() in _STRUCTURAL:
        return False
    return not _NUMBER_BEFORE_DATE.search(before)


def _grouped_digits(text: str) -> list[Candidate]:
    found = []
    for match in _GROUPED.finditer(text):
        if re.search(r"\^[+\u2212-]?\Z", text[max(0, match.start() - 2) : match.start()]):
            continue  # a caret power's grouped exponent: the powers rule reads it whole (#210)
        number = match.group()
        groups = re.split(r"[ \u00a0\u2009\u202f]", number)
        if (
            not _NARROW.search(number)
            and len(groups) < 3
            and not _whole_thousands(text, match.start(), groups)
        ):
            continue  # "Table 2 100" could be two numbers; one plain-space group is not enough
        if _NARROW.search(number) and " " in number:
            continue  # mixed separators: not one grouped number
        words = ",".join(groups)
        found.append(
            Candidate(*match.span(), words, f'digits grouped as "{number}" read as "{words}"')
        )
    return found


def _powers(text: str, plain: str, x_read: Callable[[str, int], bool]) -> list[Candidate]:
    found: list[tuple[Candidate, int | None]] = []
    for pattern in (_POWER_OF_TEN, _SIGNED_POWER, _TIMES_TEN):
        for match in pattern.finditer(text):
            if pattern is not _TIMES_TEN and _x_unread_before(text, match.start("base"), x_read):
                continue  # "0x10²": the x is left as printed, so is the power after it
            start, end = match.span("exp")
            words = f" to the power of {exponent_words(match['exp'])}"
            found.append(
                (
                    Candidate(start, end, words, _power_reason(text, match, words)),
                    match.start("base"),
                )
            )
    for match in bracket_powers(text):
        start, end = match.span("exp")
        words = f" to the power of {exponent_words(match['exp'])}"
        found.append((Candidate(start, end, words, _power_reason(text, match, words)), None))
    for match in closed_powers(text):
        start, end = match.span("exp")
        words = _power_words(exponent_printed(match))
        if text[end : end + 1].isalnum():
            # "x\u2074m" is "x to the power of four m": "4 m" would be metres on a second run
            digit = words[-1:]
            words = f"{words[:-1]}{_DIGIT_WORDS[int(digit)] if digit.isdigit() else digit} "
        reason = f'power "{match.group()}" read with "{words.strip()}"'
        found.append((Candidate(start, end, words, reason), None))
    molar = molar_signs(plain)  # "10^-3M"
    for match in _CARET.finditer(plain):
        if _x_unread_before(text, match.start("base"), x_read):
            continue  # "0x10^3": the x is left as printed, so is the power after it
        if _MONTH_AND_YEAR.match(plain, match.end()):
            continue  # "3^1999-02-01" is "3^1 February 1999" after a first run (#3087)
        start, end = match.span("exp")
        grouped = match["grouped"]
        exponent = (
            ",".join(re.split(r"[ \u00a0\u2009\u202f]", grouped))
            if grouped
            else match["braced"] or match["paren"] or match["bare"]
        )
        if match["base"].isalpha() and read_with_its_unit(text, match.start("base"), end, "en"):
            # "2 m^2", "per m^2", "2 m^4 s^-1": the units step's, as "2 m²" is ("2 square
            # metres", #379, #230, #2176); not a power the units step reads apart from its
            # letter, after "per" too ("per m^(5)" is "per metre" and "^(5)", #2174)
            continue
        if match["base"].isalpha() and _unit_after_a_power_read(text, match.start("base"), end):
            continue
        if match["unit"] is not None and not (end in molar or unit_glued(plain, match.end(), "en")):
            continue  # "10^2m": the letter may go on the power, so it is left as printed
        words = (
            _power_words(exponent)
            if match["base"].isalpha()
            else f" to the power of {exponent_words(exponent)}"
        )
        base = None if match["base"].isalpha() else match.start("base")
        found.append((Candidate(start, end, words, _power_reason(text, match, words)), base))
    caret = {c.start for c, _base in found}
    found += [
        (c, None) for c in unit_powers(text, plain, "en", _power_words) if c.start not in caret
    ]
    for match in _LETTER_POWER.finditer(plain):
        if match["base"] in SQUARED_STATISTICS and match["exp"] == "²":
            continue
        if _BEFORE_A_SIDE.match(plain, match.end()) and not holding(
            readings_of("units", text, "en"), match.start("base")
        ):  # "a = 5, b\u00b2 = 4" (#3114)
            exponent = "".join(SUPER_DIGIT.get(c, c) for c in match["exp"])
            words = _letter_power(exponent) or f" to the power of {exponent_words(match['exp'])}"
            reason = _power_reason(text, match, words)
            found.append((Candidate(*match.span("exp"), words, reason), None))
            continue
        if _after_sign(text, match.start("base")):
            continue
        if read_with_its_unit(text, match.start("base"), match.end("exp"), "en"):
            continue  # "3 × 10⁸ m s⁻¹", "5 mmol m⁻² s⁻¹": the units step's (#2577)
        before = text_before(plain, match.start("base"))
        chain = _UNIT_CHAIN.search(before)
        if chain and _unit_reads(text, match.start("base") - len(chain[0]), match.start("base")):
            continue
        if _UNIT_CHAIN_AFTER_FRACTION.search(before):
            continue
        if unit_read_after_per(plain, match.start("base"), "en"):
            continue  # "per m³": the units step's ("per cubic metre", #230)
        start, end = match.span("exp")
        exponent = "".join(SUPER_DIGIT.get(c, c) for c in match["exp"])
        words = _letter_power(exponent) or f" to the power of {exponent_words(match['exp'])}"
        found.append((Candidate(start, end, words, _power_reason(text, match, words)), None))
    # the base is the number whose reading changes: "3:10²" is left as printed (`_unjoined`);
    # a letter base (None) is read the same whatever stands before it. A minus sign glued to
    # a number before the base joins it too ("10−4⁻⁴" would read "10−4" as a power next time),
    # but a spaced one is read as "minus" in the same run ("5 − 10⁶").
    return [
        c
        for c, base in found
        if base is None
        or not (_joined_before(text, base) or GLUED_MINUS.match(text, max(0, base - 2), base))
    ]


def _x_read(text: str, end: int) -> bool:
    """True if the units step reads the "x" right after the number that ends at `end`."""
    return x_read_after(text, end, "en")


def _x_read_or_borrowed(printed: str, borrowed: list[Candidate]) -> Callable[[str, int], bool]:
    """`_x_read`, true also for an "x" of `printed` this step reads with the units step's
    words (`_xs_read_after_dates`, `_xs_read_after_romans`, `_xs_read_after_fractions`,
    `_xs_read_after_powers`)."""
    at = {x.start for x in borrowed}

    def read(text: str, end: int) -> bool:
        x = end + 1 if text[end : end + 1] == " " else end
        return (x in at and text == printed) or _x_read(text, end)

    return read


def _x_unread_before(text: str, base: int, x_read: Callable[[str, int], bool]) -> bool:
    """True if the power's base at `base` is glued after an "x" that follows a number and
    that the units step leaves as printed: a second run finds "0x10^3" as printed too, while
    an x it reads ("1x10^3", "1 times 10^3") leaves the base free on both runs (#1826)."""
    if text[base - 1 : base] not in ("x", "X") or not _NUMBER_BEFORE_X.search(
        text, max(0, base - 3), base
    ):
        return False
    end = base - 2 if text[base - 2 : base - 1] == " " else base - 1
    return not x_read(text, end)


def _after_sign(text: str, base: int) -> bool:
    """True if a letter's power at `base` stands after "." or "," and a space that a second
    run still finds there: an abbreviation read as words, such as "e.g." ("for example"),
    leaves no full stop, so its power is read on both runs (#564)."""
    if text[max(0, base - 2) : base] not in (". ", ", "):
        return False
    found = ending_at(readings_of("abbreviations", text, "en"), base - 1)
    return found is None or found.words.rstrip()[-1:] in (".", ",")


def _unit_reads(text: str, chain: int, base: int) -> bool:
    """True if a letter's power at `base`, after the unit chain from `chain`, is left to the
    units step: it reads the letter as a unit, or reads nothing in the chain, which a second
    run then finds as printed. A chain whose units it reads as words without the letter
    ("5 mg x²", "5 milligrams x²" next time) is none (#564)."""
    found = readings_of("units", text, "en")
    if holding(found, base) is not None:
        return True
    return not any(r.start < base and chain < r.end for r in found)


def _unit_after_a_power_read(text: str, base: int, end: int) -> bool:
    """True if the letter at `base`, whose caret power ends at `end`, stands right after a
    power this step has read in words, and the units step reads it with its power after that
    power's number alone: "m^2" in "10 to the power of 2 m^2". The first run left it to the
    units step after the printed power ("10^2 m^2"), so this one does too (#2155)."""
    low = max(0, base - WINDOW)
    said = _power_said_before().search(text, low, base)
    if said is None:
        return False
    number = said.start("number")
    return read_with_its_unit(text[number : end + WINDOW], base - number, end - number, "en")


@cache
def _power_said_before() -> re.Pattern[str]:
    signs = words("en").signs
    power, minus = re.escape(signs["^"]), re.escape(signs["\u2212"])
    return re.compile(rf"(?<!\w){power} (?:{minus} )?(?P<number>\d+)[ \u00a0]\Z")


def _letter_power(exponent: str) -> str | None:
    return {"2": " squared", "3": " cubed"}.get(exponent)


_DIGIT_WORDS = ("", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")


def _power_words(exponent: str) -> str:
    """The words for a power after a letter or a unit."""
    return _letter_power(exponent) or f" to the power of {exponent_words(exponent)}"


def _power_reason(text: str, match: re.Match[str], words: str) -> str:
    printed = text[match.start("base") : match.end("exp")]
    return f'power "{printed}" read with "{words.strip()}"'


def _minus_signs(text: str) -> list[Candidate]:
    # the reason quotes the sign as printed: the minus sign or a figure dash
    return [
        Candidate(
            m.start(),
            m.end(),
            " minus " if _stands_apart(text, m.start()) else "minus ",
            f'"{m[0].strip()}" before a number read as "minus"',
        )
        for m in _MINUS.finditer(text)
        if not _unit_power_sign(text, m.start())
    ]


def _unit_power_sign(text: str, at: int) -> bool:
    """True if the minus sign at `at` is the sign of a caret power that the units step reads
    with its unit: "2 s^−1" is "2 per second", as "2 s^-1" is. Read as "minus" here, the sign
    would win over that reading, and a second run would find the unit read alone ("2 seconds
    to the power of minus 1", #1363)."""
    caret = at - 2 if text[at - 2 : at] == "^{" else at - 1
    if caret < 0 or text[caret] != "^":
        return False
    unit = holding(readings_of("units", text, "en"), caret)
    return unit is not None and unit.end > at


def _stands_apart(text: str, at: int) -> bool:
    """True if the "minus" read for the sign at `at` needs a space before it.

    After spacing accents that follow something printed: a kept accent would join the "m" on
    a second run ("3˙minus 3" as "3ṁinus 3"), and a dropped one glues the words before it
    ("5 metresminus 3"); after accents at a text's start or a space, the characters step
    drops them and nothing is left to glue (#1395). With no accent, after another step's
    reading or a sign left as printed ("5 degreesminus 3", "$minus 3", #1912); not where
    "minus" starts what it belongs to: at a text's start, after a space, an opening bracket
    or quote ("(minus 3)"); nor after a slash, which the slashes step reads "x/minus 3" on
    purpose, or a "<" or ">" the statistics step leaves as printed, a piece of an arrow, when
    a minus sign follows it but would read alone on a second run ("A <− 3", #1010)."""
    before = text[:at].rstrip(_ACCENT_CHARS)
    if len(before) < at:
        return before[-1:].strip() != ""
    return not (before[-1:] in ("/", "<", ">") or _opens(before))


def _opens(before: str) -> bool:
    """True if `before` is empty or ends in white space, an opening bracket or an opening
    quote; a straight quote opens after any of these ("'−3'"), and closes or is a prime
    after anything else ("x'−3")."""
    last = before.rstrip("\"'")[-1:]
    return last.strip() == "" or unicodedata.category(last) in {"Ps", "Pi"}


def _counts(
    text: str,
    forced: Mapping[tuple[int, int], bool] | None = None,
    spots: dict[tuple[int, int], bool] | None = None,
    editions: bool = False,
) -> list[Candidate]:
    """The four-digit numbers read as counts. A year-like number that only the word before
    it decides (`_counted`) is put in `spots`, where one is given, with whether the rule
    counts it; `forced` says for such a number whether it is a count, whatever the rule
    says (#1654).

    A range of them is judged as one number and its ends read alike (#1349): "2019–2020 kg"
    is no year at one end and a count at the other. It raises no doubt, since a choice for
    one end would split it."""
    found = []
    # past a page pair too where the document cites two editions (D-812, #2094)
    removed = Removed(text, "en", editions=editions)
    for run in _ranged(text):
        last = run[-1]
        if len(run) == 1 and int(last.group()) % 100 == 0:
            continue  # "1000", "1200": read right as a year and as a number
        if _hours_of_a_clock(text, run):
            continue
        judged = _judged(removed, text_before(text, run[0].start()), last)
        if judged is None:
            continue
        counted, unsure = judged
        if unsure and len(run) == 1:
            if spots is not None:
                spots[last.span()] = counted
            if forced is not None:
                counted = forced.get(last.span(), counted)
        if not counted:
            continue
        for match in run:
            number = match.group()
            if int(number) % 100 == 0:
                continue  # a range's "1900": read right either way, as on its own
            words = f"{number[0]},{number[1:]}"
            reason = f'"{number}" read as a number, not a year'
            found.append(Candidate(*match.span(), words, reason))
    return found


# "arrived at 1745 hrs", "from 1615 to 1745 hrs": a time of day, no count (#2944)
_CLOCK_BEFORE = re.compile(
    r"\b(?:[Aa]t|[Uu]ntil|[Tt]ill|[Ff]rom|[Bb]etween|\d{4}\s(?:to|and|or)|\d{4}\s?[\u2013-])\s?\Z"
)
_CLOCK_AFTER = re.compile(r"\s?(?:hrs?\b\.?|hours\b|h\b)(?!\s(?:of|per)\b)")
_CLOCK = re.compile(r"(?:[01]\d|2[0-4])[0-5]\d")


def _hours_of_a_clock(text: str, run: list[re.Match[str]]) -> bool:
    return (
        all(_CLOCK.fullmatch(number.group()) for number in run)
        and _CLOCK_AFTER.match(text, run[-1].end()) is not None
        and _CLOCK_BEFORE.search(text_before(text, run[0].start())) is not None
    )


def _unit_glued_at(text: str) -> Callable[[int], bool]:
    """Whether the units step reads a unit from a position in `text`, glued to the number
    before it ("1-3cm" is "1-3 centimetres" after it): a range before it is read (#1932)."""
    years: set[int] | None = None

    def glued(at: int) -> bool:
        nonlocal years
        if text.startswith("y", at):  # this step's own: "3-4y" is "3 to 4 years" (#3029)
            if years is None:
                years = {told.start for told in years_told(text)}
            return at in years
        return unit_glued(text, at, "en")

    return glued


def _ranged(text: str) -> list[list[re.Match[str]]]:
    """The four-digit numbers in runs: those joined by a dash N2 reads "to" share a run, so
    a second run, seeing "to" between them, reads them as the first one does."""
    joins = {(c.start, c.end) for c in english_ranges(text, _unit_glued_at(text))}
    runs: list[list[re.Match[str]]] = []
    for match in _FOUR_DIGITS.finditer(text):
        if runs and (runs[-1][-1].end(), match.start()) in joins:
            runs[-1].append(match)
        else:
            runs.append([match])
    return runs


def _judged(removed: Removed, before: str, match: re.Match[str]) -> tuple[bool, bool] | None:
    """Whether the four-digit number of `match`, after `before`, is a count, and whether
    that is unsure; None where it is no number the voice reads apart."""
    # what follows is judged past the citations and links removed after the number, as a
    # second run sees it: "1234 [12] × 5" is "1234 × 5" then (#1735)
    seen = removed.seen_after(match.end())
    if _size_by(seen, match.end()):
        return None  # "1920x1080", "1024X768": a size, its digits read as printed (#1037)
    x_after = _X_AFTER.match(seen, match.end())
    times_x = x_after is not None and x_read_after(seen, match.end(), "en")
    if x_after is not None and not x_after.group().startswith(" ") and not times_x:
        return None  # "1234xy": no "times", so no number the voice reads apart
    if _after_power().search(before):
        return None  # "x to the power of 1112" is the exponent of "x¹¹¹²" a first run read
    if _AFTER_OPERATOR.search(before):
        return True, False
    return _counted_before_sign(
        seen, match.end(), before, int(match.group()), x_after if times_x else None
    )


def _size_by(text: str, end: int) -> bool:
    """True if the units step reads the sign glued right after the number ending at `end`
    "by", as a size ("1920x1080"): a second run sees "1920 by 1080", no count there."""
    found = holding(readings_of("units", text, "en"), end)
    return found is not None and found.start == end and found.words.strip() == "by"


# the words other steps say there come from the readings, so a reading changed in its own
# step reaches these rules too (#1113)
@cache
def _before_equals() -> re.Pattern[str]:
    said = words_of("statistics", "en").signs["="]
    return re.compile(_BEFORE_EQUALS.replace("{equals}", re.escape(said)))


@cache
def _before_times() -> re.Pattern[str]:
    said = words_of("units", "en").signs["\u00d7"]
    return re.compile(_BEFORE_TIMES.replace("{times}", re.escape(said)))


@cache
def _after_power() -> re.Pattern[str]:
    """What this step writes right before a power's exponent, at the end of a text (#1897)."""
    return re.compile(rf"\b{re.escape(words('en').signs['^'])}\s+\Z")


@cache
def _not_plural() -> frozenset[str]:
    """Words ending in "s" that are no plural noun, with the statistics step's arrow words
    that are one word: "1234 ⇒ A" is "1234 implies A" after it (#796)."""
    arrows = words_of("statistics", "en").arrows.values()
    return _NOT_PLURAL | {said for said in arrows if " " not in said}


def _counted_before_sign(
    text: str, end: int, before: str, value: int, times_x: re.Match[str] | None
) -> tuple[bool, bool]:
    """Whether the number is a count by what follows it, and whether that is unsure (only
    `_counted` says so). Before "=", "×" or an "x" read as
    "times" it is a number, read so on both runs, since a second run sees "equals" and
    "times" there (#844, #870). A year-like one is left as printed before "=" or "equals"
    (#844), and before "×" or "times" too where a number of three or more digits follows
    ("1920x1080", a size, #870) or a word before makes it a year ("in 2019 times"); before
    "×" or "times" otherwise it is a count, not "twenty nineteen times" (#871). Otherwise
    `_counted`."""
    if _before_equals().match(text, end):
        return value not in _YEAR_LIKE, False
    times = times_x or _before_times().match(text, end)
    if times is None:
        return _counted(text, end, before, value)
    if value not in _YEAR_LIKE:
        return True, False
    previous = _PREVIOUS_WORD.search(before)
    return times["size"] is None and not (
        previous is not None and previous["word"].lower() in _YEAR_WORDS
    ), False


def _unit_after(text: str, end: int) -> Reading | None:
    """The units step's reading of a unit right after the number ending at `end`, glued or
    after a space or line break, or None."""
    unit = first_from(readings_of("units", text, "en"), end)
    if unit is None or text[end : unit.start].strip():
        return None
    return unit


_SCREEN = re.compile(r" ?(?:px|pixels?)(?!\w)")
_BY_BEFORE = re.compile(r"\d(?:[x\u00d7]| by )\Z")


def _counted(text: str, end: int, before: str, value: int) -> tuple[bool, bool]:
    """Whether a plural word follows and no word before makes the number a year, and whether
    that is unsure: a year-like number before a plural, with no year word before it, may be
    either, and only a capital before it makes the rule say year (#1654). A unit the units
    step reads after the number is as a plural, whatever its first word: a number of what it
    measures ("2019 kg", #563; "2019 kWh", "2019 Hz", #1349)."""
    screen = _SCREEN.match(text, end)
    if screen and _BY_BEFORE.search(before):
        return False, False  # "1920 by 1080 pixels", its sides read alike (#2728)
    unit = _unit_after(text, end)
    if unit is not None:
        if not unit.words.split():
            return False, False
        # "constant 2015 USD": prices of a year, or a sum the voice says the same way (#2722)
        if 1500 <= value <= 2099 and unit.words.strip() in CURRENCIES:
            return False, False
    elif not screen:
        following = _NEXT_WORD.match(text, end)
        if not following:
            return False, False
        if not all(_plural(form) for form in _joined_forms(following["word"].split("\n"))):
            return False, False
    if not 1500 <= value <= 2099:
        return True, False
    if _PERIOD_BEFORE.search(before) or _PRICE_BEFORE.search(before) or after_standard(before):
        return False, False
    previous = _PREVIOUS_WORD.search(before)
    if previous is None:
        return not _after_an_author(before), True
    # "in 2019 studies", "the 2019 guidelines", "ACL 2023 papers": the number is a year
    if previous["word"].lower() in _YEAR_WORDS:
        return False, False
    return not previous["word"][0].isupper(), True


def _after_an_author(before: str) -> bool:
    """True if `before` ends in an author's name and a comma (`_NAME_AND_COMMA`), so the
    number after it is the year of an author-year citation, with the citation's bracket or
    without it (#1424)."""
    found = _NAME_AND_COMMA.search(before)
    if found is None:
        return False
    name = found["name"]
    if name != "et al." and (not name[0].isupper() or name in sentence_openers("en")):
        return False
    place = _PREVIOUS_WORD.search(before, 0, found.start())
    return place is None or place["word"].lower() not in _PLACE_WORDS


def _joined_forms(parts: list[str]) -> set[str]:
    """The words the line-end hyphen step may join `parts` into that decide whether all of
    them are a plural (`_plural`), each hyphen kept or not: a count needs a plural whichever
    way it is joined. Two decide for all of them, so a word split at many line ends costs no
    more than one (#1238): a word's ending changes only with its last hyphen, kept in the
    first and dropped in the second, and only the second, with no hyphen, can be a listed
    word; the listed plurals are looked for with every hyphen dropped either way."""
    return {"".join(parts), "".join(part[:-1] for part in parts[:-1]) + parts[-1]}


def _plural(word: str) -> bool:
    # "chil-dren" is the plural that a split "chil-" and "dren" may be joined into (#1238)
    return (
        word in _PLURALS
        or word.replace("-", "") in _PLURALS
        or (
            word.endswith("s")
            and not word.endswith(("ss", "us", "'s"))
            and word not in _not_plural()
        )
    )


def _range_joins(text: str, ranges: list[Candidate]) -> frozenset[tuple[int, int]]:
    """The spans that join a label's range: N2's range dashes and a ratio's colon, which a
    second run finds as "to" (#2250), the printed "to" and "through", and a range dash before
    a bracket (#1380)."""
    return frozenset(
        {(c.start, c.end) for c in ranges}
        | {m.span() for m in _WORD_RANGE.finditer(text)}
        | {m.span() for m in _BRACKET_RANGE.finditer(text)}
    )


def _trailing_zeros(text: str, joins: frozenset[tuple[int, int]]) -> list[Candidate]:
    """The numbers with trailing zeros that stand on their own (`_unjoined`), read with their
    zeros, or as a label's whole numbers.

    A label's number joined by a range is read all the same (#1380): its range is read "to"
    in the same run, and a second run sees no point left, so it reads the same.
    """
    starts, ends = {s for s, _ in joins}, {e for _, e in joins}
    found = []
    for match in _TRAILING_ZERO.finditer(text):
        start, end = match.span()
        if len(match["fraction"]) == 2 and (
            text[start - 1 : start] in _MONEY or _MONEY_AFTER.match(text, end)
        ):
            continue
        labelled = _labelled(text, start, joins)
        if (_JOINED_AFTER.match(text, end) and not (labelled and end in starts)) or (
            _joined_before(text, start) and not (labelled and start in ends)
        ):
            continue
        if labelled:
            words = f"{match['whole']} point {match['fraction']}"
            reason = f'"{match.group()}" read as a label or version, "{words}"'
        else:
            words = f"{match['whole']} point {' '.join(match['fraction'])}"
            reason = f'"{match.group()}" read with its trailing zeros as "{words}"'
        found.append(Candidate(*match.span(), words, reason))
    return found


def _labelled(text: str, start: int, joins: frozenset[tuple[int, int]]) -> bool:
    number = _NUMBER_AT.match(text, start)
    if number is None or not _label_shaped(number.group()):
        return False
    for _ in range(_LONGEST_LIST):
        # a list's joining word is no label word: "2 and" is looked past first
        listed = _LISTED_AFTER.search(text, max(0, start - WINDOW), start)
        if listed is None:
            word = _LABEL_WORD.search(text, max(0, start - WINDOW), start)
            if word is None:
                word = _SOFTWARE_COMPARED.search(text, max(0, start - WINDOW), start)
                return word is not None and word["word"] in _SOFTWARE
            return word is not None and (
                word["word"] in _SOFTWARE or word["word"].lower() in _structural_labels()
            )
        if listed["comma"] and _shape(listed["number"]) != _shape(number.group()):
            return False
        # a range's first end is a label itself ("Sections 0.10–3.20" holds values)
        if listed["range"] is not None and (
            listed.span("range") not in joins or not _label_shaped(listed["number"])
        ):
            return False
        start = listed.start()
    return False


_NUMBER_AT = re.compile(r"\d+(?:\.\d+)?")


def _label_shaped(number: str) -> bool:
    whole, _, fraction = number.partition(".")
    return int(whole) != 0 and (fraction == "0" or not fraction.startswith("0"))


def _shape(number: str) -> str:
    return re.sub(r"\d", "9", number)


@cache
def _structural_labels() -> frozenset[str]:
    return _STRUCTURAL & words_of("units", "en").labels


# the last fraction of a range, which has a word itself: "1/2–2/3 of cases" (#2757)
_RANGE_TO_FRACTION = re.compile(
    r"(?:\s?[\u2013\u2014]\s?|\sto\s)(?P<n>\d)/(?P<d>\d\d?)(?![\w/:\u207a\u207b^-]|[.,]\d|\s?\d)"
)


def _range_to_fraction(text: str, end: int) -> bool:
    """True if the fraction that ends at `end` is the first of a range of two fractions."""
    last = _RANGE_TO_FRACTION.match(text, end)
    return (
        last is not None
        and int(last["d"]) in _FRACTION_WORDS
        and 0 < int(last["n"]) < int(last["d"])
    )


# "RSVP by 5/12": a day, whichever of the two is the month (#3107)
_DUE_BY = re.compile(
    r"\b(?:RSVP|[Rr]espond|[Rr]eply|[Dd]ue|[Ss]ubmit\w*|[Rr]egister|[Aa]pply|[Pp]ay|[Rr]eturn|[Dd]eadline)"
    r"(?:\s(?:by|on|before|until)|:|\sis)\s\Z"
    # "on Mon., 3/4" (#3123)
    r"|\b(?:Mon|Tues?|Wed|Thu(?:rs?)?|Fri|Sat|Sun)(?:day|nesday|urday)?(?:\.,?|,)\s\Z"
)


def _fractions(text: str) -> list[Candidate]:
    found = []
    for match in _FRACTION.finditer(text):
        n, d = int(match["n"]), int(match["d"])
        if n > d or d == 0:
            continue  # "24/7", "3/2": no reading that is right everywhere
        if _DUE_BY.search(text, max(0, match.start() - 24), match.start()):
            continue
        start = match.start("n") + len(match["n"])
        if d == n + 1 and slash_labels(text, match.start(), "en"):
            words = " and "
            reason = f'two labels "{match.group()}" read as "{n}{words}{d}"'
            found.append(Candidate(start, start + 1, words, reason))
            continue
        pair = slash_pair(text, match)
        if pair is not None:
            found += pair
            continue
        # a word for the denominator would part it from a number joined to it ("3/5 2.50")
        if (
            d in _FRACTION_WORDS
            and 0 < n < d
            and (
                not _JOINED_AFTER.match(text, match.end()) or _range_to_fraction(text, match.end())
            )
        ):
            one, many = _FRACTION_WORDS[d]
            words = f" {one if n == 1 else many}"
        else:
            words = f" {OUT_OF} "
            start, end = start, start + 1
            found.append(Candidate(start, end, words, f'"{match.group()}" read as "{n}{words}{d}"'))
            continue
        found.append(
            Candidate(start, match.end(), words, f'fraction "{match.group()}" read as "{n}{words}"')
        )
    return found
