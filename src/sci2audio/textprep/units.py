"""Units after a number, and the symbols around numbers, read as words (TP-10, K8).

D-236 to D-242. The voice spells nearly every unit symbol ("mg/kg" as "M G slash K G", "m²"
as "M two") and reads "~" as "tilde". This step proposes one `replace` edit per unit
expression, magnitude letter or symbol, with the words of `data/<language>/units.toml`:

- **Units** only right after a number (digits, maybe a decimal part, a range "1–2" or an
  exponent "10⁸", "10^8", "3e-3"): "3.5 mg/kg" reads "3.5 milligrams per kilogram". A unit
  of one ASCII letter needs a space after the number ("5 m", never "1990s" or "2D"); longer
  units may be glued ("9kg" reads "9 kilograms"). No unit is read after a label word ("Figure 2
  A"), nor after the number of a source as the citations step reads a numeric citation
  ("reference 12 mg", "Quellen 2 bis 6 kg"; printed so too): it numbers a source and is no
  quantity (#405).
  Nor after the year of a written-out date ("12 March 2019 W"), nor an initial after a year
  ("In 2019 A. Smith", #2199).
  In English a list of labels runs on over a range ("Figs. 2–3", "Figures 2 to 3"): after a
  number in it past the range, a letter, glued or set apart, is the label's ("Figures 2–3B",
  "Figs. 1–3 s"), and a longer unit set apart is read ("Fig. 2 – 5 km", #617, #1366).
- **Plural agreement:** singular after exactly "1", plural otherwise; singular when the
  number and unit are joined by a hyphen or follow "a"/"an" ("a 5-km race" reads "a
  5-kilometre race"); every unit after "per" is singular.
- **Compounds:** "/" and negative exponents read "per" ("m s⁻¹" reads "metres per second",
  "J/(kg·K)" "joules per kilogram per kelvin"); a power 2 or 3 reads "square"/"cubic" before
  a length and "squared"/"cubed" after anything else; any other whole caret power is part of
  the compound too, read with the numbers step's words after its unit ("m^4 s^-1" reads
  "metres to the power of 4 per second", "m^-4" "per metre to the power of 4", #2176), while
  such a power in superscripts stays as printed ("m⁴", a raised digit may be a footnote
  mark), except on a unit letter right after "per" ("per m⁵" reads "per metre to the power
  of 5", #2174); a raised minus is no such mark, so "s⁻⁵" reads as "s^-5" (#2247); the number
  of a caret power with a decimal part in the language's decimal mark is read by the numbers
  step ("m^-1.5" reads "per metre to the power of 1.5", "m^1,5" "Meter hoch 1 Komma 5",
  #2175), inside a compound too ("m^-1.5 s^-1", #2285); a chain of powers ("m^2^3") and a
  decimal power with a number, a colon or an "x" glued to it ("s^2.5-3") leave the whole
  expression as printed (#2281, #2285); units joined by "·" or a space
  are one compound when each is in the table ("N m" reads "newton metres"), except that a single
  capital letter after a space is not joined unless it has an exponent ("5 m A" stays apart).
- **Degrees:** "°" after a number reads "degree(s)", "°C" "degree(s) Celsius", a spaced "K"
  "kelvin". "°C" and "°F" read as words even with no number before them ("in degrees Celsius",
  "in Grad Celsius", #2382). Another unit reads without a number after "in" or in brackets
  (`units_alone`, #3116) and stays as printed elsewhere.
- **Magnitudes:** a glued "K"/"k", "M", "B"/"bn" reads "thousand", "million", "billion"
  ("441K apps"); so does plain "40K", which nothing tells from "a 40K run". After a mass
  number set small and raised ("⁴⁰K" as a `sup` run, `footnotes.raised_numbers`) the letter is
  an element symbol: the raised digits are written as superscript digits, which is how they
  are printed and which no step reads as a number, so the letter stays as printed on both
  runs (#449). The voice reads "⁴⁰K" as it reads "40K". After a power printed in
  superscripts the letter is no magnitude either (#576): a one-letter unit glued to it reads
  as with a space ("10⁴K" as "10⁴ K", "kelvin"; German too, #815), and "M" or "B" is set apart
  ("10⁶M" reads "10⁶ M"), so a second run does not read "6M" as "6 million".
- **Raised exponents:** an exponent whose raise only its run shows ("10" and a raised "4",
  `footnotes.raised_exponents`) is read as if printed in superscripts (#576, #589).
- **Symbols:** "≈" reads "approximately" and "×" "times" (D-242: explicit, though espeak-ng
  says the same); "~" and "∼" read "about" right before a number; a letter "x" reads "times"
  between two numbers or glued after one ("10x speedup"), never after the number of a source
  ("[1] x2" is "reference 1 x2" on both runs, #1884), nor before a glued square bracket,
  which makes it an indexed name ("3x[2]" as printed, #1360); the micro sign "µ" that is not a
  unit prefix becomes the Greek "μ", which the voice reads "mu". "%" is left to the voice.

Edits cover the unit or symbol only, never the number, so they never overlap the number
steps (#67); the one exception is a raised mass number of one to three digits, which no
number rule reads (#449). Furniture and placeholder blocks are claimed whole by other steps
and skipped. The edits come from the step's readings (`find_readings`), which are also what
the other steps learn of it through the readings module (#1107). One thing only the document
knows: a unit that is the first part of a word the line-end hyphen step joins ("1234 mi-" and
"ce", "mice") is no unit, and has no edit; the readings, which see one block's text, still
read it (#1287).

**Doubts** (#1655): one letter after a number may be a unit or a variable. A slanted maths
letter ("2 𝑚", "2 ℎ") is a variable to the rule and a plain one a unit, also beside an operator
("2 m + 1"); both are reported as a doubt, and a choice reads the letter the other way. A
plain letter chosen a variable is written as its mathematical italic letter ("m" as "𝑚", a
marked edit): the slant is what a second run, which knows no choice, reads as a variable
(#1772). The readings other steps ask for know no choice. A unit of two or more slanted
letters ("5 𝑘𝑔", "5 𝜇𝑚"), and one after a degree sign ("5 °𝐶"), is a unit set in italics and
read so with no doubt; "ℓ" is the litre sign (#1709).
"""
# ruff: noqa: RUF002 (the docstrings name the symbols this step reads)

from __future__ import annotations

import bisect
import re
import unicodedata
from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass, replace
from functools import cache
from itertools import pairwise
from types import MappingProxyType

from sci2audio.core import Document, Edit, EditKind, Span
from sci2audio.textprep.charges import charge_at
from sci2audio.textprep.citations import WORDS as CITATION_WORDS
from sci2audio.textprep.doubts import Doubt, Findings, Option, doubt_id
from sci2audio.textprep.footnotes import as_superscripts, raised_exponents, raised_numbers
from sci2audio.textprep.hyphens import HYPHENS, LineEndHyphenStep
from sci2audio.textprep.notation import (
    ACCENT_IN_A_WORD,
    ARROW_JOINS,
    CALIBRATED,
    DOUBLE_ARROW,
    FILE_NUMBER_DE,
    FRACTION_POWER,
    LEFT_ARROW_TAIL,
    PERCENT_POINTS,
    RANGE_TO_EN,
    SCALE,
    SEE_CHAIN_DE,
    SLANTED_LETTERLIKE,
    SUPER,
    SUPERSCRIPTS,
    UNIT_LETTERS_BEFORE,
    UNSAID_UNIT_POWER,
    UNSIGNED,
    english_ranges,
    exponent_words,
    fold,
    in_ascii_run,
    iso_dates,
    italic,
    marked_symbols,
    ratios,
    slanted_letter,
    upright,
)
from sci2audio.textprep.quantities_de import FILLED, YEARS_SPENT
from sci2audio.textprep.readings import (
    BlockView,
    Reading,
    Removed,
    Unread,
    Words,
    first_from,
    holding,
    read_in_full_to,
    readings_of,
    second_run,
    unread_in,
    words_of,
)
from sci2audio.textprep.statistics_de import under_an_age
from sci2audio.textprep.steps import Category, Stage, StepContext, TextStep
from sci2audio.textprep.units_alone import before_a_thing, said_beside, units_alone
from sci2audio.textprep.wording import wording_for
from sci2audio.textprep.wordlists import Unit, UnitList, opens_sentence, units

MICRO_SIGN = "\u00b5"
GREEK_MU = "\u03bc"
_SUPERSCRIPT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_MINUS = "-\u2212"
_DASHES = "-\u2013\u2014\u2012"
_GAP = " \u00a0\u2009\u202f\u2007\n"  # what may stand between a number and its unit
# a number glued to a full stop, which `_numbers` keeps only where the stop ends an
# abbreviation the abbreviations step reads in full: "Max.452,5 m" is "Maximal 452,5 m" to a
# second run, which reads the unit, so the first run does too (#2172, #2221). Such a stop
# follows a letter: after a digit's, "1.234.1.234" would start a number at every point (quadratic)
_AFTER_STOP = r"|(?<=[^\W\d_]\.)(?=\d)(?P<stop>)"
# a number as printed: digits with "," groups or a leading point, a decimal part, an exponent
# not inside a power ("^-1", "^{2}", "^{-1}"), but after the x of "5x86mg" or "5 x86K"
# (the x reads "times" either way, so a second run finds the same number, #160)
_NUMBER_START = (
    r"(?:(?<![\w.,:/^\u2070-\u209f])(?<!\^[-\u2212{])(?<!\^\{[-\u2212])"
    r"|(?<=[\d⁰¹²³⁴⁵⁶⁷⁸⁹][xX])|(?<=[\d⁰¹²³⁴⁵⁶⁷⁸⁹] [xX])"  # after a power's x too (#253)
    + _AFTER_STOP
    + ")"
)
# ... in superscripts, after a caret, maybe in braces or parentheses as the numbers step reads
# it, or after a glued "e" ("3e-3 m s⁻¹", which stays as printed before its unit, #2577)
_EXPONENT = (
    r"(?P<exponent>[\u207a\u207b\u2212]?[\u2070\u00b9\u00b2\u00b3\u2074-\u2079]+"
    r"|\^[-\u2212]?\d+|\^\{[-+\u2212]?\d+\}|\^\([-+\u2212]?\d+\)|[eE][-+\u2212]?\d+)?"
)
_NUMBER = re.compile(
    _NUMBER_START + r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)" + _EXPONENT
)
# German (#113): a decimal comma and a thousands point ("2,5 km", "1.500 m"); a decimal point
# too, as statistics in German texts often print it ("2.5 s")
_NUMBER_DECIMAL_COMMA = re.compile(
    _NUMBER_START + r"(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?|[.,]\d+)" + _EXPONENT
)
# the number after a ratio's colon, which `_NUMBER_START` leaves for a clock time ("10:30")
_RATIO_SECOND = re.compile(f"(?:{SCALE}|{UNSIGNED})" + _EXPONENT)
_SIGNS = "+-\u2212\u00b1"  # a sign before "1": "-1 °C" is "minus 1", not "minus ein"
_POWERS = {
    "\u00b2": 2,
    "\u00b3": 3,
    "^2": 2,
    "^3": 3,
    "^{2}": 2,
    "^{3}": 3,
    "\u207b\u00b9": -1,
    "\u207b\u00b2": -2,
    "\u207b\u00b3": -3,
    **{f"^{m}{n}": -n for m in _MINUS for n in (1, 2, 3)},
    **{f"^{{{m}{n}}}": -n for m in _MINUS for n in (1, 2, 3)},
}
_POWER = re.compile("|".join(sorted(map(re.escape, _POWERS), key=len, reverse=True)))
# any other whole caret power is part of its unit's compound too, so "m^4 s^-1" is one
# compound, "metres to the power of 4 per second", not a power between two pieces (#2176).
# Not before a letter, digit, sign, caret, decimal part or ratio's colon ("m^4.5", "m^-4,5",
# "m^4:3"), where the exponent may be another number or a second run reads a ratio, nor with
# a leading zero, whose digits a number read would lose: there the unit is read alone and the
# numbers step judges the power.
_CARET_POWER = re.compile(
    r"\^(?:\{(?P<braced>[-\u2212]?[1-9][0-9]*)\}|(?P<bare>[-\u2212]?[1-9][0-9]*))"
    r"(?!(?![xX]\d)[\w\u207a\u207b^]|[.,]\w|:\d)"
)
# a superscript negative power with no form in `_POWERS`: a raised minus is no footnote mark,
# so "s⁻⁵" reads as "s^-5" does (#2247). One digit only: in "cm⁻¹²" the last may be a mark,
# the number of a source after "cm⁻¹", so such a unit stays as printed with its power
_RAISED_NEGATIVE = re.compile(
    f"\u207b(?P<digit>[\u2074-\u2079])(?![\\w\u207a\u207b^{SUPERSCRIPTS}]|[.,]\\w|:\\d"
    # nor before a dash or an "x" and a number, which a second run would read with the
    # number that ends the power's words ("s⁻⁵-3", "s⁻⁵ x 3")
    "|[-\u2013]\\n?\\d| ?[xX] ?\\d)"
)
_RAISED_MINUS = re.compile("\u207b[\u00b9\u00b2\u00b3\u2074-\u2079]")
# a unit's power that ends a compound before a hyphen: one after a caret, or a raised one
# before a word ("m²-Gruppe"), as a number after the hyphen may go with the power's
_POWER_END = re.compile(rf"(?:\^\{{?[-\u2212]?\d+\}}?-|[{SUPERSCRIPTS}]-[^\W\d_]\Z)")
# a caret power whose number has a decimal part in the language's decimal mark ("m^-1,5" in
# German, "m^1.5" in English) is one power, never a whole power with digits after it: the
# unit and its power's words are read here, the number after them by the numbers step, as
# any decimal ("pro Meter hoch" and "1 Komma 5", #2175). Before what ends no number, as for
# a whole power, nor before a hyphen and a digit ("m^1,5-3"), a difference or a range whose
# first number no first run reads after a caret; the other language's mark ("m^-1.5" in
# German) may be no decimal's
_DECIMAL_POWER = {
    mark: re.compile(
        rf"\^[-\u2212]?(?P<number>(?:0|[1-9][0-9]*){re.escape(mark)}[0-9]+)"
        r"(?![\w\u207a\u207b^]|[.,]\w|:\d|-\n?\d)"
    )
    for mark in ".,"
}
_LAST_DECIMAL = re.compile(r"(?<=[\^\u2212-])[0-9]+[.,][0-9]+\Z")  # one that ends its compound
_NUMBER_HERE = "\0"  # in a reading: where a decimal power's number stands inside its compound
_PLAIN_POWER = re.compile(r"[23]")  # "5 m2": a superscript the PDF gave as a plain digit
_PLAIN_NEGATIVE = re.compile(rf"[{_MINUS}]([123])")  # "m s-1", after another unit only
# ... and after a first unit that such a power is common on, unless the "1" starts a second
# amount ("5 min-1 h"): "1650 cm-1", "5 s-1", "10^5 M-1 s-1"; "5 m-1" stays (#2973)
_RECIPROCAL = frozenset({
    *("cm", "mm", "nm", "\u00b5m", "\u03bcm", "s", "ms", "min", "h", "d", "yr", "K", "kg", "mol"),
    *("M", "mM", "\u00b5M", "\u03bcM", "nM", "mL", "ml", "L"),
})  # fmt: skip
_FIRST_NEGATIVE = re.compile(
    rf"[{_MINUS}](1)(?![{_MINUS}\w\u2013/]|[.,]\d|\s(?:[cmk]?m|h|min|s|d|k?g|m?[Ll])(?![{_MINUS}\w]))"
)
# the word right before a number; an abbreviation's glued to it too, which only a number kept
# after its full stop (`_numbers`) has: "Abb.452,5 m" is a label's, as "Abb. 452,5 m" (#2172)
_WORD_BEFORE = re.compile(r"([^\W\d_][\w.]*)(?:\s+|(?<=\.))\Z")
# a label word, then labels joined by ",", "and", "or", "&" or a dash, right before a number
_ONE_LABEL = r"(?:\d+[A-Za-z]{0,2}|[A-Z]{1,2}|[ivxlIVXL]+)"
_LABEL_JOIN = r"(?:\s*(?:,|&|[-\u2013\u2014])\s*|\s+(?:and|or)\s+|,\s*(?:and|or)\s+)"
# with a decimal comma, a comma between two digits is a decimal's ("Kapitel 2,5\u20133,5 %"), which
# the numbers step reads "2 Komma 5": past it a second run finds no list of labels (#2190)
_LABEL_JOIN_DECIMAL_COMMA = (
    r"(?:\s*(?:(?<!\d),|,(?!\d)|&|[-\u2013\u2014])\s*|\s+(?:and|or)\s+|,\s*(?:and|or)\s+)"
)
_LABEL_LIST = re.compile(
    rf"(?<![\w.])([^\W\d_][\w.]*)\s+{_ONE_LABEL}(?:{_LABEL_JOIN}{_ONE_LABEL})*{_LABEL_JOIN}\Z"
)
# a letter set apart after a number, as one unit term ("3 s", "5 A."): a panel letter there
_LONE_LETTER = re.compile(r"[A-Za-z]\.?")


def _label_list(joins: tuple[str, ...], decimal_comma: bool = False) -> re.Pattern[str]:
    """`_LABEL_LIST` with the language's own joining words too ("bzw.", "sowie"), and no
    comma between two digits among the joins where the language writes a `decimal_comma`."""
    if not joins and not decimal_comma:
        return _LABEL_LIST
    words = "|".join(map(re.escape, sorted(joins, key=len, reverse=True))) or r"(?!)"
    base = _LABEL_JOIN_DECIMAL_COMMA if decimal_comma else _LABEL_JOIN
    join = rf"(?:{base}|\s+(?:{words})\s+|,\s*(?:{words})\s+)"
    return re.compile(rf"(?<![\w.])([^\W\d_][\w.]*)\s+{_ONE_LABEL}(?:{join}{_ONE_LABEL})*{join}\Z")


# a hyphen at a line end before a digit counts too: the line-end hyphen step keeps it, so a
# second run sees "~-0" (#304); so does a minus sign at a line end, which the numbers step
# reads "minus" (#336)
_TILDE = re.compile(r"[~\u223c](?=[ \u00a0]{0,2}(?:[+\u2212]\n?|-\n?)?[$\u00a3\u20ac\u00a5]?\.?\d)")
# a number, then x; the number may follow another "x" of a chain ("5x86x86")
# and may end in a power the numbers step reads ("10⁶ x1" is "10 hoch 6 x1" after it, #253)
_X_NUMBER = (
    r"(?:(?<![\w.,/-])|(?<=[\d⁰¹²³⁴⁵⁶⁷⁸⁹][xX])|(?<=[\d⁰¹²³⁴⁵⁶⁷⁸⁹] [xX])" + _AFTER_STOP + ")"
    r"(?P<number>\d+(?:[.,]\d+)*(?:[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)?)"
)
_LETTER_X = re.compile(_X_NUMBER + r"(?P<space> ?)(?P<x>[xX])")
# a number a removed link or citation may follow, white space or its bracket next (#1716)
_NUMBER_BEFORE_REMOVED = re.compile(_X_NUMBER + r"(?=[\s(\[])")
# a size: two whole numbers of two or more digits joined by a glued x or times sign, in no
# chain and no decimal ("1920x1080", "32x32"); English reads it "by" (#1037), German "mal"
_GLUED_SIZE = re.compile(
    r"(?<![\w\u00d7])(?<!\d[.,])\d{2,}(?P<x>[xX\u00d7])\d{2,}(?![\w\u00d7]|[.,]\d)"
)
# ... or with a length after it: "24 x 36 in.", "24 x 34 x 24 cm", "a 5 \u00d7 3 cm piece"; "3 x
# 10 cm" may be three of them, so a pair in centimetres needs an article or a verb before it (#3044)
_SIDES = r"(?<![\w.,\u00d7])\d+(?:\.\d+)?(?:[ \u00a0]?[xX\u00d7][ \u00a0]?\d+(?:\.\d+)?)"
# a steel beam's name: "W12\u00d726" (#3104)
_A_BEAM = re.compile(
    r"(?<!\w)(?:W|HSS|HP|MC)\d{1,2}(?P<x>[x\u00d7])\d{1,3}(?![\w\u00d7]|[.,]\d)"
    # "a 4x4 truck", "a 2x4 board" (#3107)
    r"|(?<![\w.,])4(?P<x4>[xX\u00d7])4(?=\s(?:trucks?|vehicles?|cars?|pickups?|SUVs?|vans?|drive)(?!\w))"
    r"|(?<![\w.,])2(?P<x2>[xX\u00d7])[46](?=\s(?:studs?|boards?|lumber|beams?|planks?)(?!\w))"
    # "a 9x13 pan", "the 4x100m relay" (#3111)
    r"|(?<![\w.,])\d{1,2}(?P<pan>[xX\u00d7])\d{1,2}(?=(?:-inch|-in\.|[\"\u2033])?\s(?:baking\s)?(?:pans?|dish(?:es)?|tins?|trays?)(?!\w))"
    r"|(?<![\w.,])4\s?(?P<legs>[xX\u00d7])\s?[1-8]00(?=\s?(?:-\s?)?m(?:et(?:er|re)s?)?\s"
    r"(?:(?:mixed|medley|free|freestyle|women's|men's)\s){0,2}(?:relays?|teams?)(?!\w))"
)
_SIZE_WITH_UNIT = re.compile(
    rf"{_SIDES}{{1,2}}[ \u00a0]?(?:in\.|inch(?:es)?|ft|feet|foot)(?!\w)"
    rf"|{_SIDES}{{2}}[ \u00a0]?(?:cm|mm|m)(?!\w)"
    r"|(?:(?<=\ba )|(?<=\bthe )|(?<=\beach )|(?<=\bis )|(?<=\bmeasured )|(?<=\bmeasures )"
    r"|(?<=\bmeasuring )|(?<=\bcanvas, )|(?<=\bpanel, )|(?<=\bpaper, )|(?<=\bboard, ))"
    rf"{_SIDES}[ \u00a0]?(?:cm|mm)(?!\w)"
    # "3.5\u2033 \u00d7 5\u2033", "8' x 10'" (#3092)
    r"|(?<![\w.,])\d+(?:\.\d+)?(?:[ \u00a0]?[\u2032\u2033'\"] ?[xX\u00d7] ?\d+(?:\.\d+)?){1,2}"
    r"[ \u00a0]?[\u2032\u2033'\"]"
)
# "a 2 \u00d7 2 mixed design", "a 3\u00d73 kernel": the shape of the thing named (#3117)
_SHAPE_NAMED = re.compile(
    r"(?<![\w.,\u00d7/-])\d{1,4}(?:[ \u00a0]?[xX\u00d7][ \u00a0]?\d{1,4}){1,3}(?=[ \u00a0-]"
    r"(?:(?:mixed|factorial|contingency|repeated-measures|between-subjects?|within-subjects?|full|full-rank"
    r"|convolutional|confusion|covariance|correlation|identity|rotation|diagonal|square|sparse|dense"
    r"|random|real|complex|regular|small|large)[ \u00a0]){0,2}"
    r"(?:designs?|factorials?|matri(?:x|ces)|grids?|tables?|kernels?|filters?|conv(?:olutions?)?|patch(?:es)?"
    r"|block|window|arrays?|image|crossover|lattices?|checkerboard|neighbou?rhoods?|determinants?"
    r"|tensors?|(?:max-?|average[ -])?pooling|ANOVAs?)(?!\w))"
)
# "a 4 x 6 ft. rug" is "a 4 by 6 foot rug", as "a 6 ft rug" is
_A_THING_OF = re.compile(
    r"\b(?:an?|the|this|that|each|every|one)\s(?:\d+(?:\.\d+)?\s?[xX\u00d7]\s?){1,2}\Z",
    re.IGNORECASE,
)
_THE_THING = re.compile(
    r"\.?\s(?!(?:long|wide|high|deep|tall|thick|across|and|or|in|on|by|is|was|are|were|to|for|with"
    r"|from|at|that|which|when|where|has|had|per)\b)[a-z]{3}"
)


def _sides_of_a_thing(text: str, start: int, stop: int) -> bool:
    return (
        _THE_THING.match(text, stop) is not None
        and _A_THING_OF.search(text, max(0, start - 40), start) is not None
    )


_AN_X = re.compile(r"(?<=[\d \u2032\u2033'\"])[xX\u00d7](?=[ \d])")


# the strength of a stock solution, "1\u00d7 PBS", "10x TBS buffer": the letter, no "times" (#3094)
_STRENGTH = re.compile(
    # "5x Puffer" in German (#3111)
    r"(?<![\w.,/-])\d{1,3}(?:\.\d)?[ \u00a0]?(?P<x>[xX\u00d7])[ \u00a0]"
    r"(?=(?:PBST?|TBST?|SSCT?|SSPE|TAE|TBE|TE|HBSS|HBS|RIPA|Laemmli|MOPS|SYBR"
    r"|(?:\w+[ \u00a0])?(?:buffer|master mix|loading dye|Puffer|Ladepuffer|Mastermix))(?!\w))"
)


def _size_xs(text: str) -> set[int]:
    """Where an "x" or a times sign stands between the sides of a thing: English reads it "by"."""
    sizes = {match.start("x") for match in _GLUED_SIZE.finditer(text)}
    sizes.update(match.start(match.lastgroup or 0) for match in _A_BEAM.finditer(text))
    for match in (*_SIZE_WITH_UNIT.finditer(text), *_SHAPE_NAMED.finditer(text)):
        sizes.update(x.start() for x in _AN_X.finditer(text, *match.span()))
    return sizes


_BY = "by"
_UNIT_JOINTS = "/^\u00b7\u22c5\u207b\u00b2\u00b3"  # after these, a letter is a unit: "5K/s"
_GLUED_JOINT = "\u02da\u00c5\u212b"  # a unit glued after another: only the angstrom forms
_HEX = frozenset("0123456789abcdefABCDEF")
_OPERATORS = "=+-\u2212\u00d7\u00b7/^<>\u2264\u2265"  # around "2x", it is a variable
_LOGIC_ARROW = re.compile(DOUBLE_ARROW)
# minus signs and a right arrow: one arrow to the numbers step (`notation.arrows`)
_PIECED_RIGHT_ARROW = re.compile("\u2212+\u2192")
_LOGIC_ARROW_BEFORE = re.compile(f"(?:{DOUBLE_ARROW}) *\\Z")
# the statistics step's English readings of "≤", "≥" and "=", which count as the signs around
# "2x" ("equals 4x" as "= 4x", #320); a bare "less than" or "greater than" does not, as prose
# says "less than 2x slower" (D-605). From the readings, longest first (#1113).
_SAID_SIGNS_EN = ("\u2264", "\u2265", "=")
# ... and a bare "less than" / "greater than" counts after a one-letter variable or a closing
# bracket: "y less than 2x" is the reading of "y < 2x" (#358, D-646). Not after "a", "A", "I"
# (words) nor a letter the list has as a unit ("2 s less than 2x" is "2 seconds less than"
# after the first run), filled in by `_compiled`; the words are the statistics step's "<", ">"
# ... nor the letter of a unit printed as a sign and a letter ("°C", "˚F"), as "kg" is no
# variable: a second run finds "degrees Celsius" there, prose before the words (#1355)
_COMPARED_EN = r"(?:(?<![\w.])(?![aAI{units}]\b){signed}[A-Za-z]|\)) +(?:{compared}) *\Z"
# the numbers step's English reading of a minus sign before a number counts as the sign before
# "2x", so a minus sign before "3x" and its reading "minus 3x" agree (#997), as the times sign
# and "times" do (#253); white space between them is joined to one space by then. Not after
# "plus or" or "plus/", in any case and with any white space: "plus or minus" is the reading of
# "±", which is no such sign ("± 3x" is "plus or minus 3 times"), and a second run sees its
# white space joined ("plus or\nminus" is "plus or minus" then); nor after "plus" and a glued
# dash or Unicode hyphen, which is "plus-minus" as typeset (#1021). After "Nx" the reading of a
# minus sign before a number counts as that sign too: "3x", a minus sign and "2" read "3x minus
# 2" on both runs (#1010); "minus the rest" is no such reading. The words come from the
# readings (#1193): `_minus_said_en`, `_plus_or_before_en`, `_minus_said_after_en`.
# after "Nx", a bare "less than" / "greater than" counts as the sign before a one-letter
# variable (not "a", "A", "I", which are words) or an opening bracket, mirroring
# `_COMPARED_EN`: "3x greater than y" is the reading of "3x > y" (#1010, D-646)
_COMPARED_AFTER_EN = r"\s*(?:{compared})\s+(?:(?![aAI]\b)[A-Za-z](?!\w|\.\w)|\()"
# the reading of a power ("A⁻¹" is "A to the power of minus 1", "5 A²" "5 Ampere hoch 2"): its
# number is an exponent, no unit's number, so a second run reads "A⁻¹ K" as the first did
# (#816); and the numbers step's reading of a fraction it has no word for ("17/20" is "17 out
# of 20"): the second number is no unit's number, as the printed denominator is not (#335,
# D-605). Both from the numbers step's words in the readings (#1193): `_power_said`, `_out_of`.
# the words after which a unit is read with no number before it: "per m²", "pro m²", "je kg"
# (#230, D-646)
_PER_WORDS = {"en": ("per",), "de": ("pro", "je")}
# degree temperature symbols unambiguous without a number before them (#2382)
_STANDALONE_DEGREES = (
    *("°C", "℃", "˚C", "ºC", "◦C", "∘C"),
    *("°F", "℉", "˚F", "ºF", "◦F", "∘F"),
)
_DOUBT = "unit-or-variable"
_UNIT, _VARIABLE = "a", "b"
_VARIABLE_OPTION = Option(_VARIABLE, "a variable or symbol, read as printed")
_DOUBT_QUESTION = "Is the letter after this number a unit, or a variable or symbol?"
# each slanted letter that may be a unit costs one more reading of its block: a block
# with more of them raises no such doubt, so the cost stays linear in its length
_BLOCK_SLANTED = 8
_OPENING = "([{\u201c\u2018\"'"
_CLOSING = ".,;:!?)]}\u201d\u2019\"'"


@dataclass(frozen=True)
class _Term:
    """One unit of an expression, with its power, and whether it stands after "per"."""

    unit: Unit
    # a whole exponent above 0; a negative one makes the term a denominator; 0 for a decimal
    # one, whose number stands after the term's words and is read by the numbers step
    # ("m^1,5", #2175)
    power: int
    per: bool


@dataclass(frozen=True)
class _Table:
    """The unit list compiled for matching."""

    words: UnitList
    by_form: dict[str, Unit]
    pattern: re.Pattern[str]
    magnitude: re.Pattern[str]
    number: re.Pattern[str]  # a number as the language prints it
    label_list: re.Pattern[str]  # labels in a list, right before a number
    # the same for the numbers of sources, a range's "to" among the joins (#405)
    source_list: re.Pattern[str]
    sources: frozenset[str]  # "reference", "references": the citations step's words
    # a range's "to" between labels, as the numbers step writes it for the dash (#1366)
    label_range: re.Pattern[str] = re.compile(r"(?!)")
    # the comparison signs as the statistics step reads them, which count as signs around
    # "2x" ("gleich 2x" as "=2x"; English "equals 4x" as "= 4x", #320)
    said_operators: re.Pattern[str] = re.compile(r"(?!)")
    # text the step leaves as printed: a German court's file number ("13 W 17/12", #243) and a
    # symbol with the mark over it said ("5 m-hat", #2709)
    kept: re.Pattern[str] = re.compile(r"(?!)")
    language: str = "en"
    # a bare comparison word after a variable, which counts as the sign before "2x" (#358)
    compared: re.Pattern[str] = re.compile(r"(?!)")
    # "per", "pro", "je" before a unit with no number (#230, D-646)
    per_word: re.Pattern[str] = re.compile(r"(?!)")
    # the units printed as one ASCII letter ("m", "s", "K"), which may be variables (#1655)
    letters: frozenset[str] = frozenset()
    # a source's number and the page word the citations step reads after it, right before a
    # page number: "12, page ", "12, pages 3 to " (#2162)
    source_page: re.Pattern[str] = re.compile(r"(?!)")
    # unambiguous degree temperature symbols ("°C", "°F" and variants) read with no number (#2382)
    standalone: re.Pattern[str] = re.compile(r"(?!)")


@dataclass(frozen=True)
class _Spot:
    """A number and the one letter after it that may be a unit or a variable, in the text
    read: from the number's start to the letter's end."""

    start: int
    end: int
    words: str  # the unit's words there
    # the readings a slanted letter gets as a unit (the rule reads none); empty for a plain
    # letter, which the rule reads as a unit
    unit: tuple[Reading, ...] = ()
    # a plain letter chosen a variable is written as this, slanted, which a second run with
    # no choice reads as a variable too (#1772); empty for a slanted letter
    as_variable: Reading | None = None


class _Joins:
    """The words the line-end hyphen step joins in a document, asked once and only where a
    reading ends at a line-end hyphen (#1287)."""

    def __init__(self, document: Document, context: StepContext) -> None:
        self._document = document
        self._context = context
        self._joined: dict[int, frozenset[int]] | None = None

    def unsplit(self, view: BlockView, found: Sequence[Reading]) -> Sequence[Reading]:
        """`found` without the readings that end at a hyphen the line-end hyphen step joins:
        the first part of a word split at a line end, which is no unit ("mi-" and "ce" are
        "mice", not "milesce"), as a second run sees the joined word. Where the step keeps
        the hyphen ("km-" and "scale"), the unit is read as in the printed "km-scale"."""
        read = view.read
        ending = [r for r in found if r.end > r.start and _hyphen_at(read, r.end)]
        if not ending:
            return found
        if self._joined is None:
            self._joined = LineEndHyphenStep().joined(self._document, self._context)
        hyphens = self._joined.get(view.index, frozenset())
        split = {r for r in ending if view.printed_span(r.end, r.end + 1)[0] in hyphens}
        return [r for r in found if r not in split] if split else found


def _hyphen_at(text: str, position: int) -> bool:
    return position < len(text) and text[position] in HYPHENS


class UnitStep(TextStep):
    """Read units after numbers, magnitude letters and number symbols as words."""

    id = "units"
    languages = ("en", "de")
    category = Category.NUMBERS_AND_UNITS
    stage = Stage.INLINE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return self.examine(document, context).edits

    def examine(self, document: Document, context: StepContext) -> Findings:
        table = _compiled(context.language)
        if table is None:
            return Findings([])
        raised = raised_numbers(document) if table.words.magnitudes else {}
        exponents = raised_exponents(document)
        edits = []
        doubts: list[Doubt] = []
        joins = _Joins(document, context)
        run = second_run(self.id, document, context)
        # a page pair goes as a citation where the document cites two editions (D-812)
        editions = run.editions
        for view in run.blocks():
            index, text = view.index, view.block.text
            # a raised exponent is read as printed, in superscripts (#576)
            printed = view.standing_in(as_superscripts(text, exponents.get(index, ())))
            # upright maths letters as the plain letters the characters step makes of them
            # last (D-150): a bold "1 s" is "1 s" to a second run, which reads "eine Sekunde"
            # (#1082); so are slanted units of more than one letter (#1709)
            plain = _as_read(printed.read, table)
            readings: Sequence[Reading] = joins.unsplit(
                printed, readings_of(self.id, printed.read, context.language, editions=editions)
            )
            spots = _spots(plain, readings, table, context.language, editions)
            chosen: frozenset[Reading] = frozenset()
            if spots:
                readings, unsure, chosen = self._with_doubts(printed, spots, readings, context)
                doubts += unsure
            found = printed.edits(
                lambda _, index=index, readings=readings, plain=plain, chosen=chosen: [
                    self._edit(index, reading, plain, reading in chosen) for reading in readings
                ]
            )
            edits += self._mass_numbers(text, found, raised.get(index, ()), table)
        return Findings(edits, tuple(doubts))

    def _with_doubts(
        self,
        view: BlockView,
        spots: Sequence[_Spot],
        readings: Sequence[Reading],
        context: StepContext,
    ) -> tuple[Sequence[Reading], list[Doubt], frozenset[Reading]]:
        """A block's readings under the context's choices, its doubts, one for each of
        `spots` over the number and its letter on the printed text, and the readings that
        write a plain letter chosen a variable slanted. `readings` are the rule's own. A
        chosen unit adds the spot's readings to them, a chosen variable takes those inside
        the spot away, so no reading outside a spot hangs on its choice; a plain letter is
        written slanted then, so a second run, which knows no choice, reads it so too (#1772).

        Two spots whose printed spans overlap raise no doubt: the rule decides there."""
        placed = sorted(
            ((view.printed_span(spot.start, spot.end), spot) for spot in spots),
            key=lambda pair: pair[0],
        )
        unsure: list[tuple[Doubt, _Spot]] = []
        for at, ((start, end), spot) in enumerate(placed):
            before = placed[at - 1][0][1] if at else 0
            after = placed[at + 1][0][0] if at + 1 < len(placed) else end
            if start < before or after < end:
                continue
            span = Span(view.index, start, end)
            options = (Option(_UNIT, f'a unit, read as "{spot.words}"'), _VARIABLE_OPTION)
            rule = _VARIABLE if spot.unit else _UNIT
            doubt = Doubt(
                doubt_id(self.id, _DOUBT, span),
                self.id,
                _DOUBT,
                span,
                _DOUBT_QUESTION,
                options,
                rule,
            )
            unsure.append((doubt, spot))
        added: list[Reading] = []
        dropped: list[_Spot] = []
        slanted_ones: list[Reading] = []
        for doubt, spot in unsure:
            option = context.chosen(doubt.id)
            if option is None or not doubt.offers(option) or option == doubt.rule:
                continue
            if option == _UNIT:
                added += spot.unit
            else:
                dropped.append(spot)
                if spot.as_variable is not None:
                    slanted_ones.append(spot.as_variable)
        added += slanted_ones
        if added or dropped:
            kept = [
                reading
                for reading in readings
                if not any(s.start <= reading.start and reading.end <= s.end for s in dropped)
            ]
            readings = sorted([*kept, *added], key=lambda r: (r.start, r.end))
        return readings, [doubt for doubt, _ in unsure], frozenset(slanted_ones)

    def _mass_numbers(
        self, text: str, edits: list[Edit], raised: Collection[tuple[int, int]], table: _Table
    ) -> list[Edit]:
        """A magnitude letter after a raised mass number is no "thousand": "⁴⁰K" is
        potassium-40 (#449). Its magnitude edit becomes a `replace` of the raised digits with
        superscript digits, so the letter stays as printed and a second run, which sees no
        run tags, reads "⁴⁰K" the same. A mass number begins a word: a raised run glued after
        a letter or a digit ("10⁴K", an exponent) keeps its magnitude edit (#572)."""
        ends = {end: start for start, end in raised}
        kept = []
        for edit in edits:
            start = ends.get(edit.span.start)
            letter = text[edit.span.start : edit.span.end]
            if (
                start is None
                or (start > 0 and text[start - 1].isalnum())
                or table.magnitude.fullmatch(letter) is None
            ):
                kept.append(edit)
                continue
            digits = text[start : edit.span.start]
            kept.append(
                Edit(
                    Span(edit.span.block, start, edit.span.start),
                    EditKind.REPLACE,
                    reason=f'raised "{digits}" before "{letter}" kept as printed, not "thousand"',
                    step=self.id,
                    replacement=digits.translate(_SUPERSCRIPT),
                )
            )
        return kept

    def _edit(self, index: int, found: Reading, text: str, chosen: bool = False) -> Edit:
        """The edit of one reading, whose reason names the printed text it replaces, with its
        white space joined (the space a compound's hyphen takes in is no part of it).
        `chosen` marks a plain letter written slanted as the answer to its doubt (#1772)."""
        shown = " ".join(text[found.start : found.end].split())
        reads = found.words.strip()
        said = f'"{shown}" read as "{reads}"'
        if chosen:
            said = f'"{shown}" written slanted: a variable, as chosen'
        elif found.words == GREEK_MU and shown == MICRO_SIGN:
            said = f'micro sign "{MICRO_SIGN}" read as the Greek letter "{GREEK_MU}"'
        elif reads == shown:  # "10⁶M": the letter set apart from the power (#576)
            said = f'"{shown}" after a power is no magnitude: set apart, kept as printed'
        return Edit(
            Span(index, found.start, found.end),
            EditKind.REPLACE,
            reason=said,
            step=self.id,
            replacement=found.words,
        )


def _spots(
    plain: str, readings: Sequence[Reading], table: _Table, language: str, editions: bool
) -> list[_Spot]:
    """The spots of a block's text (`plain`, its upright maths letters folded) where one
    letter after a number may be a unit or a variable (#1655), `readings` being the rule's:

    - a slanted maths letter ("2 𝑚"), a variable to the rule, that is read as a unit once it
      is set upright, when nothing else in the block reads differently for it;
    - a letter the rule reads as a unit with an operator right after it or right before its
      number ("2 m + 1", "x = 2 m"), where it may be a factor.

    A magnitude letter and "x" as "times" are never asked about."""
    letters = table.letters
    spots: list[_Spot] = []
    numbers: dict[int, int] | None = None
    for reading in readings:
        at = reading.start
        if reading.end - at != 1 or plain[at] not in letters or reading.words[:1] == " ":
            continue  # a glued letter is read after a power only, or as a magnitude
        if numbers is None:
            numbers = {found.end(): found.start() for found in _numbers(table.number, plain, table)}
        start = _number_before(plain, at, numbers)
        if start is not None and _beside_operator(plain, start, at + 1):
            written = Reading(at, at + 1, italic(plain[at]), reading.category)
            spots.append(_Spot(start, at + 1, reading.words.strip(), as_variable=written))
    if plain.isascii():
        return spots
    slanted = [
        (at, letter)
        for at, char in enumerate(plain)
        if slanted_letter(char) and (letter := fold(char)) in letters
    ]
    if not slanted:
        return spots
    if numbers is None:
        numbers = {found.end(): found.start() for found in _numbers(table.number, plain, table)}
    after_number = [
        (start, at, letter)
        for at, letter in slanted
        if (start := _number_before(plain, at, numbers)) is not None
    ]
    if len(after_number) > _BLOCK_SLANTED:
        return spots
    known = set(readings)
    for start, at, letter in after_number:
        upright = plain[:at] + letter + plain[at + 1 :]
        upright_there = readings_of(UnitStep.id, upright, language, editions=editions)
        new = tuple(reading for reading in upright_there if reading not in known)
        unit = [reading for reading in new if (reading.start, reading.end) == (at, at + 1)]
        if (
            len(unit) != 1
            or unit[0].words[:1] == " "
            or len(upright_there) != len(known) + len(new)
            or any(reading.start < start or reading.end > at + 1 for reading in new)
        ):
            continue
        spots.append(_Spot(start, at + 1, unit[0].words.strip(), new))
    return spots


def _number_before(text: str, at: int, numbers: dict[int, int]) -> int | None:
    """Where the number starts that the letter at `at` stands after, as `_unit_after` joins
    them: a gap of up to two characters or a hyphen between; `numbers` are the text's
    numbers, start by end."""
    end = at
    while end > 0 and at - end < 2 and text[end - 1] in _GAP:
        end -= 1
        if end in numbers:
            break
    if end == at and text[at - 1 : at] == "-":
        end -= 1
    return numbers.get(end)


def _beside_operator(text: str, start: int, end: int) -> bool:
    """True if an operator stands right after the letter that ends at `end` or right before
    the number that starts at `start`, spaces aside. A hyphen that joins words or digits is
    none: "5 m-long", "2-3 m"."""
    after = end
    while after < len(text) and text[after] == " ":
        after += 1
    sign = text[after : after + 1]
    if sign and sign in _OPERATORS and not (sign == "-" and text[after + 1 : after + 2].isalpha()):
        return True
    before = start
    while before > 0 and text[before - 1] == " ":
        before -= 1
    sign = text[before - 1 : before]
    if not sign or sign not in _OPERATORS:
        return False
    return not (sign == "-" and before == start and text[before - 2 : before - 1].isalnum())


def find_readings(text: str, language: str, *, editions: bool = False) -> list[Reading]:
    """The step's readings in `text`, one per edit it makes there, in text order: the rules
    of this module, which the step's edits and every other step's questions both come from.
    `editions` is the document's edition signal, which the step knows: a page pair it makes
    a citation that goes is looked past as other citations are (D-812, #2094)."""
    table = _compiled(language)
    if table is None:
        return []
    # upright maths letters as the plain letters the characters step makes of them, so a
    # step that asks about a bold "2,55 m" hears what this step says there (#1083)
    return _without_overlaps(_found(_as_read(text, table), table, editions))


# a run of maths letters that may be a unit set in italics, maybe after a micro sign or a
# Greek mu ("µ𝑚"), and the degree sign that may stand before it ("°C" set in italics)
_MATHS_RUN = re.compile(
    "(?P<degree>[\u00b0\u02da\u00ba])?(?P<run>[\u00b5\u03bc]?"
    f"[\U0001d400-\U0001d7ff{''.join(sorted(SLANTED_LETTERLIKE))}]+)"
)
_MICRO = "\u00b5\u03bc"


def _as_read(text: str, table: _Table) -> str:
    """`text` as the step reads it, same length: upright maths letters plain (`upright`),
    and slanted ones plain where they print a unit set in italics (#1709). That is a word of
    two or more maths letters, maybe after a micro sign, that is a unit as plain letters
    ("5 𝑘𝑔", "5 𝜇𝑚", "5 µ𝑚", "5 𝑘𝑔²"), or maths letters after a degree sign that are a
    temperature with it ("5 °𝐶"). One slanted letter is a variable (#1087) and stays."""
    plain = upright(text)
    if plain.isascii():
        return plain
    pieces = []
    at = 0
    for found in _MATHS_RUN.finditer(text):
        start, end = found.span("run")
        run = found["run"]
        letters = run.lstrip(_MICRO)
        if (
            (start and text[start - 1].isalpha())
            or text[end : end + 1].isalpha()
            or not letters.isalpha()
        ):
            continue
        unit = fold(run)
        if (len(run) > 1 and unit in table.by_form) or (
            found["degree"] and found["degree"] + unit in table.by_form
        ):
            pieces += [plain[at:start], unit]
            at = end
    return "".join(pieces) + plain[at:] if pieces else plain


def _numbers(pattern: re.Pattern[str], text: str, table: _Table) -> Iterator[re.Match[str]]:
    """The numbers `pattern` finds in `text`, a number glued to a full stop only where that
    stop ends an abbreviation the abbreviations step reads in full (`_AFTER_STOP`)."""
    for match in pattern.finditer(text):
        if match["stop"] is None or read_in_full_to(text, match.start(), table.language):
            yield match


# a written-out date up to its year: a month and maybe a day after it ("12 March ", "March
# 12, ", "12. März "); whether the word is a month is asked of the citations step's list
_MONTH_BEFORE = re.compile(
    r"(?<!\w)(?P<month>[^\W\d_]+)\.?(?:\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?)?(?P<comma>,)?\s+\Z"
)
# the years each numbers step reads as years
_YEARS = {"en": re.compile(r"1[5-9]\d\d|20\d\d"), "de": re.compile(r"1[1-9]\d\d|20\d\d")}
# the hundreds the German numbers step reads a year with, before its last digits: "März 19
# hundert 98 W" on a second run, whose "98" is as much the year's as "1998" was
_HUNDREDS_BEFORE = re.compile(r"(?<!\w)1[1-9] hundert \Z")
_HUNDREDS_REST = re.compile(r"\d{1,2}")
# the words a year follows, before a letter that may be an initial
_YEAR_WORD_BEFORE = {
    "en": re.compile(r"(?<!\w)(?:in|since|until)\s+\Z", re.IGNORECASE),
    "de": re.compile(r"(?<!\w)(?:in|im(?:\s+Jahre?)?|seit|bis)\s+\Z", re.IGNORECASE),
}
_INITIAL = re.compile(r"[A-Z]\.(?=(?:\s+|-)(?P<name>[^\W\d_]))")
_DATE_WINDOW = 32  # longer than a month's name and a day, or the words before a year


def _year_start(text: str, number: re.Match[str], language: str) -> int | None:
    """Where the year starts that `number` is or ends, or None if it is no year's number."""
    start = number.start()
    if language == "de" and _HUNDREDS_REST.fullmatch(number.group()):
        hundreds = _HUNDREDS_BEFORE.search(text, max(0, start - _DATE_WINDOW), start)
        return hundreds.start() if hundreds else None
    years = _YEARS.get(language)
    return start if years is not None and years.fullmatch(number.group()) else None


def _is_dates_year(text: str, number: re.Match[str], unit: str, language: str) -> bool:
    """True for the year of a written-out date, which is no quantity: "12 March 2019 W" is no
    "2019 watts" (#2199), as the day of an ISO date is none (#2057). After a day and a comma a
    `unit` of more than one letter is a quantity's all the same: "On March 12, 2019 kg were
    delivered" weighs a load, and the numbers step asks which it is (#1682)."""
    year = _year_start(text, number, language)
    if year is None:
        return False
    before = _MONTH_BEFORE.search(text, max(0, year - _DATE_WINDOW), year)
    return (
        before is not None
        and not (before["day"] and before["comma"] and len(unit) > 1)
        and before["month"][0].isupper()
        and before["month"].lower() in CITATION_WORDS[language].months
    )


# "In 2019 PJ Smith wrote": two initials that are a unit too (#2958)
_INITIALS = re.compile(r"(?P<name>[EGMPT]J|MN|PB)(?=\s[A-Z][a-z])")


# "para. 2 cl. 1" is a clause, "50 fl. und 3 kr." guilders and kreuzers (#2962)
_CLAUSE = re.compile(r"cls?\.\s\d")
# "y = 2 sec x", "3 sec(x)" is a secant and "In 2010 sec. 4 changed" a section (#3099)
_NO_SECOND = re.compile(
    r"sec(?:\.\s\d|(?:[\u00b2\u00b3]|\^\d|\s(?:squared|cubed))?(?:\(|\s?[b-z\u03b1-\u03c9](?!\w)|\s\d?[xt](?!\w)))"
)
_REFERENCE = re.compile(
    r"(?:\u00a7|(?<!\w)(?:para|art|sec|sched|abs|s)(?:s?\.|agraphs?|icles?|tions?|ule|atz)|Artikel)"
    r"\s\Z",
    re.IGNORECASE,
)
_GUILDERS = re.compile(r"fl\.\s(?:[a-z\u00e4\u00f6\u00fc]|\d+\s(?:kr|Kr|x|\u00df))")


_IN_A_SIZE = re.compile(r"\d\s?(?:[x\u00d7]|by)\s?\Z")
_HIGH = re.compile(r"(?P<unit>[mcdk]?m)\sh\.(?!\w)")  # "12 cm h." is high, no hours (#3099)


# "5 nm off the coast" (#2972)
_AT_SEA = re.compile(
    r"nm\s(?:off(?:shore)?(?!\w)|(?:from|(?:north|south|east|west)\w*\sof)\s(?:the\s)?(?:coast|shore|port|harbou?r))"
)


def _is_no_unit(text: str, number: int, start: int, language: str) -> bool:
    """True if the letters at `start` are a clause, old money or miles at sea."""
    if language == "en" and (_AT_SEA.match(text, start) or _NO_SECOND.match(text, start)):
        return True
    if _CLAUSE.match(text, start):
        return _REFERENCE.search(text, max(0, number - 12), number) is not None
    return language == "de" and _GUILDERS.match(text, start) is not None


def _initial_after_year(text: str, number: re.Match[str], start: int, language: str) -> bool:
    """True if the letter at `start` is an initial after a year: "In 2019 A. Smith wrote" is no
    "2019 amperes" (#2199). A word that opens a sentence is no name, so "bis 2000 V. Danach"
    keeps its volts."""
    initial = _INITIAL.match(text, start) or _INITIALS.match(text, start)
    if (
        initial is None
        or not initial["name"].isupper()
        or opens_sentence(text, initial.end(), language)
    ):
        return False
    year = _year_start(text, number, language)
    return (
        year is not None
        and _YEAR_WORD_BEFORE[language].search(text, max(0, year - _DATE_WINDOW), year) is not None
    )


# counts of men and women side by side: "(12 f, 12 m)", "60 w; 60 m", "12 m/8 w" (#2667). All
# their letters are small or all capital, and "m" stands with "f" or "w"; "5 W"
# alone is watts and "5 m" alone metres
_COUNT = r"\d{1,3}(?:[.,]\d{3})+|\d+"
_SEXES = {
    "en": {"m": "male", "f": "female"},
    "de": {"m": "m\u00e4nnlich", "w": "weiblich", "f": "weiblich", "d": "divers"},
}
_SEX_JOIN = {"en": r"\s?[,;/]\s?|,?\s(?:and|&)\s", "de": r"\s?[,;/]\s?|\s(?:und|u\.)\s"}
_SEX_LISTS = {
    language: re.compile(
        rf"(?<![\w.,/\u2013-])(?:{_COUNT})\s?(?P<first>[{letters}])"
        rf"(?:(?:{_SEX_JOIN[language]})(?:{_COUNT})\s?[{letters}])+"
        r"(?![\w\u00b0-\u00b3\u00b7\u207a-\u207f/^*-]|\.\w)"
    )
    for language, letters in (("en", "mfMF"), ("de", "mwfdMWFD"))
}
# "(14 w., 10 m.)": the letters with their full stops, in brackets (#2884)
_SEXES_WITH_STOPS = re.compile(
    rf"(?<=\()(?:[^()]{{0,40}}?\s)??(?P<list>(?:{_COUNT})\s?[mwfd]\."
    rf"(?:(?:,\s?|\s(?:und|u\.|and|&)\s)(?:{_COUNT})\s?[mwfd]\.)+)(?=\))"
)
_SEX_WITH_STOP = re.compile(r"(?<=[\d\s])(?P<letter>[mwfd])\.")
_SEX_LETTER = re.compile(r"(?<=[\d\s])(?P<letter>[A-Za-z])(?P<slash>\s?/\s?)?(?![A-Za-z])")


# shares of them, "(52 % w, 48 % m)", "51.5% F": German reads a small one alone too, as no metre
# stands after a percent sign; an English one alone needs people before it, as "10% F" may be a mix
# (#2876)
_PERCENT = r"\d{1,3}(?:[.,]\d+)?\s?%\s?"
_SHARE_BEFORE = r"(?<![\w.,/\u2013-])"
_SHARE_END = r"(?![\w\u00b0-\u00b3\u00b7\u207a-\u207f/^*%-]|\.\w)"
_SHARES = {
    language: re.compile(
        rf"{_SHARE_BEFORE}{_PERCENT}[{letters}]{_SHARE_END}"
        rf"(?P<more>(?:(?:{_SEX_JOIN[language]}){_PERCENT}[{letters}]{_SHARE_END})*)"
    )
    for language, letters in (("en", "mfMF"), ("de", "mwdMWD"))
}
_SHARE_LETTER = re.compile(r"(?<=[%\s])[A-Za-z](?![A-Za-z])")
_STOP_WITHIN = re.compile(r"\.(?=[,;)]|\s[a-zäöü])")
_PEOPLE = re.compile(
    r"\b(?:adults?|patients?|participants?|people|students?|children|volunteers?|respondents?"
    r"|subjects?|men|women|persons|teachers?|workers?|[Nn]\s?=)(?!\w)(?:[^.;:!?]|(?<=\d);){0,60}\Z"
)
_WINDOW_OF_PEOPLE = 90
# "(w, 8 J.)", "(F, 34 y)"
_SEX_AND_AGE = {
    "en": re.compile(r"(?<=\()(?P<letter>[mfMF])(?=,\s\d{1,3}\s?(?:y|yrs?\.?|years?)(?:\sold)?\))"),
    "de": re.compile(r"(?<=\()(?P<letter>[mwdMWD])(?=,\s\d{1,3}\s?(?:J\.|Jahre)\))"),
}
_YEARS_OF = re.compile(r"(?<=\([mfMF],\s)\d{1,3}(?P<short>\s?y)(?=\))")


def _sex_shares(text: str, language: str) -> Iterator[Reading]:
    """The letters of shares of men and women, and of one person and their age."""
    words = _SEXES.get(language)
    if words is None:
        return
    for found in _SHARES[language].finditer(text):
        listed = {letter[0] for letter in _SHARE_LETTER.finditer(text, *found.span())}
        both = {"m"} < {"f" if letter in "wWfF" else letter.lower() for letter in listed}
        if language == "de" and not both and not listed <= {"m", "w"}:
            continue  # "12 % d. Fälle" is "der Fälle", "18 % W" tungsten
        if language == "en" and not both:
            before = text[max(0, found.start() - _WINDOW_OF_PEOPLE) : found.start()]
            if text[found.end() : found.end() + 1] != ")" or _PEOPLE.search(before) is None:
                continue
        for letter in _SHARE_LETTER.finditer(text, *found.span()):
            lead = "" if text[letter.start() - 1].isspace() else " "
            stop = language == "de" and _STOP_WITHIN.match(text, letter.end())
            end = letter.end() + bool(stop)  # "62 % w., M = 34 J."
            yield _reads(letter.start(), end, lead + words[letter[0].lower()])
    for match in _SEX_AND_AGE[language].finditer(text):
        yield _reads(*match.span(), words[match["letter"].lower()])
    if language == "en":
        for match in _YEARS_OF.finditer(text):
            yield _reads(*match.span("short"), " years")


def _sexes(text: str, language: str) -> Iterator[Reading]:
    """The letters of a list of men and women, read as words (`_SEX_LISTS`)."""
    words = _SEXES.get(language)
    if words is None:
        return
    for found in _SEXES_WITH_STOPS.finditer(text):
        stopped = list(_SEX_WITH_STOP.finditer(text, *found.span("list")))
        printed = {match["letter"] for match in stopped}
        if "m" in printed and len(printed) > 1 and printed <= words.keys():
            for match in stopped:
                lead = "" if text[match.start() - 1].isspace() else " "
                yield _reads(*match.span(), lead + words[match["letter"]])
    for found in _SEX_LISTS[language].finditer(text):
        letters = list(_SEX_LETTER.finditer(text, *found.span()))
        printed = {match["letter"] for match in letters}
        small = {letter.lower() for letter in printed}
        if not ("m" in small and small & {"f", "w"} and (small == printed or not small & printed)):
            continue
        for match in letters:
            lead = "" if text[match.start() - 1].isspace() else " "
            after = ", " if match["slash"] else ""
            yield _reads(match.start(), match.end(), lead + words[match["letter"].lower()] + after)


# a blood pressure's slash: "120/80 mmHg", and those before it in a list that ends in the unit,
# "from 142/91 to 128/82 mmHg" (#2670)
_PRESSURE = r"\d{2,3}\s?/\s?\d{2,3}"
_PRESSURES = re.compile(
    rf"(?<![\w.,/-]){_PRESSURE}(?:[^\w.;:]{{1,3}}(?:(?:to|and|or|vs\.|bis|auf|und|oder)\s)?"
    rf"{_PRESSURE})*(?P<unit>\s?mm ?Hg)(?!\w|\s?/)"
)
_SLASH = re.compile(r"\s?/\s?")
_OVER = {"en": " over ", "de": " zu "}


def _pressures(text: str, table: _Table) -> Iterator[Reading]:
    """Each slash of the blood pressures before "mmHg" (`_PRESSURES`), and the unit."""
    over = _OVER.get(table.language)
    if over is None:
        return
    for found in _PRESSURES.finditer(text):
        for slash in _SLASH.finditer(text, *found.span()):
            yield _reads(*slash.span(), over)
        yield _reads(*found.span("unit"), f" {table.by_form['mmHg'].plural}")


# "M" alone is molar or million (#2588); before a reagent it is molar, in both languages
_REAGENT = (
    r"(?:NaOH|KOH|LiOH|HCl|HNO3|HNO₃|H2SO4|H₂SO₄|NaCl|KCl|LiCl|NH4Cl|NH₄Cl|MgCl2|MgCl₂"
    r"|CaCl2|CaCl₂|NaHCO3|NaHCO₃|Na2CO3|Na₂CO₃|Tris|HEPES|EDTA|urea|guanidine|sucrose|glucose"
    r"|sorbitol|imidazole|sodium|potassium|Harnstoff|Natronlauge|Salzsäure|Schwefelsäure)"
)
_MOLAR = re.compile(rf"(?<=\d)[ \u00a0](?P<unit>M)(?=[ \u00a0]{_REAGENT}(?![^\W\d_]))")


# "10^5 M\u207b\u00b9 s\u207b\u00b9", how fast molecules bind: "M" is no million here (#2973)
_INVERSE = r"(?:\u207b\u00b9|\^[-\u2212]1|\^\{[-\u2212]1\}|[-\u2212]1)"
_THIN = "[ \u00a0\u202f\u2009]"
_PER_MOLAR = re.compile(
    rf"(?<=[\d\u2070\u00b9\u00b2\u00b3\u2074-\u2079\}}])"
    rf"(?P<gap>{_THIN}?)"
    rf"(?P<unit>M{_INVERSE})"
    rf"(?:(?:{_THIN}|[\u00b7\u22c5])?(?P<next>s|cm|min|h){_INVERSE})?"
    r"(?![\w\u207a\u207b^/]|[.,]\d)"
)


def _per_molar(text: str, table: _Table) -> Iterator[Reading]:
    per = table.words.words["per"]
    for found in _PER_MOLAR.finditer(text):
        said = f"{per} molar"
        if found["next"]:
            said += f" {per} {table.by_form[found['next']].singular}"
        yield _reads(found.start("unit"), found.end(), said if found["gap"] else f" {said}")


# "389 kcal/1628 kJ": the energy of a food in two units, no quotient (#2979)
_ENERGIES = re.compile(
    r"(?<=\d)[ \u00a0\u202f]?(?P<one>kcal|kJ)(?P<slash>\s?/\s?)(?=\d)"
    r"\d+(?:[.,]\d+)*(?P<other>[ \u00a0\u202f]?(?!(?P=one))(?:kcal|kJ))(?![\w/\u00b7^])"
)


def _energies(text: str, table: _Table) -> Iterator[Reading]:
    for found in _ENERGIES.finditer(text):
        yield _reads(*found.span("slash"), ", ")
        yield _reads(*found.span("other"), f" {table.by_form[found['other'].strip()].plural}")


def _molar(text: str) -> Iterator[Reading]:
    """Each "M" after a number and before a reagent: "1 M NaOH" is "1 molar NaOH" (#2694)."""
    for found in _MOLAR.finditer(text):
        yield _reads(*found.span("unit"), "molar")


def _found(text: str, table: _Table, editions: bool = False) -> Iterator[Reading]:
    shares = list(_sex_shares(text, table.language))
    share_letters = {reading.start for reading in shares}
    listed = [
        *_sexes(text, table.language),
        *shares,
        *_pressures(text, table),
        *_molar(text),
        *_per_molar(text, table),
        *_energies(text, table),
    ]
    yield from listed
    units_found: list[tuple[int, int]] = [(reading.start, reading.end) for reading in listed]
    listed_starts = {reading.start for reading in listed}
    kept = _kept(text, table)
    k = 0
    dashes = sorted(c.start for c in english_ranges(text)) if table.language == "en" else []
    numbers = list(_numbers(table.number, text, table))
    removed = Removed(text, table.language, editions=editions)
    words = table.words.words
    english = table.language == "en"
    sizes = _size_xs(text) if english else set()
    strengths = {match.start("x") for match in _STRENGTH.finditer(text)}
    letter_x = _letter_x(text, table, sizes, editions)
    letter_x.update({x: "X" for x in strengths if text[x] in "xX"})
    if english:
        # a ratio by a number's glued x only where this step reads the x, as the numbers step
        # judges it: "5x86:1 mg" is "5 times 86 to 1 milligram" on both runs (#1850, #1875)
        found_ratios = ratios(text, lambda _, end: _x_at(text, end) in letter_x)
        after_ratio = [_RATIO_SECOND.match(text, found.end) for found in found_ratios]
        numbers = sorted(
            [*numbers, *(m for m in after_ratio if m is not None)], key=lambda m: m.start()
        )
    for match in numbers:
        while k < len(kept) and kept[k][1] <= match.start():
            k += 1  # numbers come in text order: one walk over the spans (linear)
        if k < len(kept) and kept[k][0] <= match.start():
            continue  # "Az. 13 W 17/12": a court's file number, no "13 Watt" (#243)
        found = _unit_after(text, match, table, dashes, removed)
        if found is not None and (
            letter := next((at for at in sorted(share_letters) if found[0] < at < found[1]), None)
        ):
            # "48 % m": the percent sign's unit stops before the letter (#2876)
            found = _unit_after(text[:letter].rstrip(), match, table, dashes, removed)
        if found is None:
            continue
        start, end, reads, gender = found
        if (
            start in listed_starts
            or _is_dates_year(text, match, text[start:end], table.language)
            or _initial_after_year(text, match, start, table.language)
            or _is_no_unit(text, match.start(), start, table.language)
        ):
            continue
        units_found.append((start, end))
        yield from _around_decimals(text, start, end, reads, table)
        if gender and (one := _one(text, match, table, gender)) is not None:
            yield _reads(match.start(), match.end(), one)
    unit_ends = {end for _, end in units_found}
    for match in table.per_word.finditer(text):
        found_per = _unit_after_per(text, match.end(), table)
        if found_per is not None:
            # its micro sign is the unit's prefix, as after a number: "pro" and the micro
            # sign before "m" is "pro Mikrometer" on a first run, not the Greek letter and "m"
            # that only a second run reads as the unit (#2178)
            units_found.append(found_per[:2])
            yield from _around_decimals(text, *found_per, table)
    for start, end in units_alone(text):
        # "in kg/m\u00b3", "BMI (kg/m\u00b2)" (#3116)
        if any(start < taken_end and taken < end for taken, taken_end in units_found):
            continue
        whole = _expression(text, start, table)
        if whole is None or whole[1] != end:
            continue
        said = _reading(whole[0], not before_a_thing(text, start, end), table)
        if not said_beside(text, start, end, said):
            units_found.append((start, end))
            yield _reads(start, end, said)
    occupied = sorted(units_found)
    u = 0
    unsaid = UNSAID_UNIT_POWER[table.words.decimal]
    decimal = _DECIMAL_POWER[table.words.decimal]
    for match in table.standalone.finditer(text):
        start, end = match.span()
        while u < len(occupied) and occupied[u][1] <= start:
            u += 1
        if (u < len(occupied) and occupied[u][0] < end) or not _boundary(text, end):
            continue
        if unsaid.match(text, end) or (
            decimal.match(text, end) and _expression(text, start, table) is None
        ):
            continue  # with its power left as printed ("°C^2^3"), so is the degree
        lead = " " if start > 0 and text[start - 1].isalnum() else ""
        units_found.append((start, end))
        yield _reads(start, end, lead + table.by_form[match.group()].plural)
    for position, char in enumerate(text):
        if char == "\u00d7" and _single(text, position, "\u00d7"):
            said = _BY if position in sizes else "X" if position in strengths else words["times"]
            yield _symbol(text, position, said)
        elif char == "\u2248" and _single(text, position, "\u2248"):
            yield _symbol(text, position, words["approximately"])
        elif char == MICRO_SIGN and not any(s <= position < e for s, e in units_found):
            yield _reads(position, position + 1, GREEK_MU)
    for match in _TILDE.finditer(text):
        # "5~10" stays; after a unit, its power included ("5 m3~5", "Å³~5"), "~" is "about"
        head = text[max(0, match.start() - 3) : match.start()].rstrip(" \u00a0")
        after_number = head[-1:].isascii() and head[-1:].isdigit()
        said_already = _ABOUT_BEFORE.search(text, max(0, match.start() - 16), match.start())
        if said_already and not after_number:
            # "about ~50" is "about 50", not said twice (#2835)
            after = re.compile(r"[ \u00a0]*").match(text, match.end())
            yield _reads(match.start() - 1, after.end() if after else match.end(), " ")
        elif not after_number or max(0, match.start() - 3) + len(head) in unit_ends:
            yield _symbol(text, match.start(), words["about"], before_number=True)
    for x, said in letter_x.items():
        yield _symbol(text, x, said)
    for x, said in _x_past_removed(text, table, removed, editions):
        if x not in letter_x:
            yield _symbol(text, x, said)


def _kept(text: str, table: _Table) -> list[tuple[int, int]]:
    """The spans no number of which is read with a unit after it, in order and apart: the
    table's `kept` text and every ISO date, whose day is no quantity: "2019-03-12 W" is no
    "12 Watt" (#2057). The numbers step then leaves such a date as printed, as a second run
    would read its year with the unit."""
    spans = sorted(
        [
            *(found.span() for found in table.kept.finditer(text)),
            *(found.span() for found in iso_dates(text, table.language)),
        ]
    )
    merged: list[tuple[int, int]] = []
    for start, end in spans:
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def _letter_x(
    text: str, table: _Table, sizes: Collection[int], editions: bool = False
) -> dict[int, str]:
    """Each letter "x" after a number that is read as words, by where it stands, in text
    order: "by" in a glued size, "times" where it stands for that (`_times_x`)."""
    times = table.words.words["times"]
    read: dict[int, str] = {}
    unsaid = _unsaid_xs(text, table)
    for match in _numbers(_LETTER_X, text, table):
        if match.start("x") in unsaid:
            continue  # "s^2,5x": the unit's power stays as printed, and the x with it (#2285)
        if _numbers_a_source(text, match.start("number"), table):
            continue  # "Reference 1 x2" is a bracket's reading: "[1] x2", no "1 times 2" (#1884)
        if match.start("x") in sizes:
            read[match.start("x")] = _BY
        elif _times_x(
            text,
            match,
            times,
            table.said_operators,
            table.words.decimal,
            table.compared,
            english=table.language == "en",
            editions=editions,
        ):
            read[match.start("x")] = times
    for match in _X_AFTER_UNIT.finditer(text):
        if match["unit"] in table.by_form:
            read[match.start("x")] = times
    for x in sizes:
        if text[x] in "xX" and _INCH_BEFORE.search(text, max(0, x - 3), x):
            read[x] = _BY  # "8.5\" x 11\"" (#3092)
    return dict(sorted(read.items()))


_INCH_BEFORE = re.compile(r"[\u2032\u2033'\"] ?\Z")


# the "x" of a size after its first unit, "4 m x 5 m" (#2812)
_X_AFTER_UNIT = re.compile(
    r"(?<![\w.,])\d+(?:[.,]\d+)? ?(?P<unit>[^\W\d_]{1,3}) (?P<x>[xX]) (?=\d)"
)


def _unsaid_xs(text: str, table: _Table) -> set[int]:
    """Where an "x" stands that is glued to a unit's power that is not said."""
    xs: set[int] = set()
    for power in UNSAID_UNIT_POWER[table.words.decimal].finditer(text):
        letters = UNIT_LETTERS_BEFORE.search(text, max(0, power.start() - 16), power.start())
        if letters is not None and letters.group() in table.by_form:
            xs.update(at for at in range(*power.span()) if text[at] in "xX")
    return xs


def _x_at(text: str, end: int) -> int:
    """Where the "x" stands that follows the number ending at `end`, glued or after a space."""
    return end + 1 if text[end : end + 1] == " " else end


def _x_past_removed(
    text: str, table: _Table, removed: Removed, editions: bool = False
) -> Iterator[tuple[int, str]]:
    """Where an "x" after a number is read as words only past a link or citation that its
    step removes between the number and the x, or between the x and the number after it,
    and those words: a second run, without them, reads "5 [12] x 3" as "5 x 3", "5 times 3"
    (#1716), as a unit is read past them (#540, #1710). Whether it is read is asked of the
    text as a second run sees it there, the removals cut out and the white space they leave
    kept."""
    words = table.words.words
    english = table.language == "en"
    for number in _numbers(_NUMBER_BEFORE_REMOVED, text, table):
        past, kept = removed.left(number.end())
        # the text is copied only where something is removed: rare, so no time over a block
        seen = text if past == number.end() else text[: number.end()] + kept + text[past:]
        found = _LETTER_X.match(seen, number.start())
        if found is None or _numbers_a_source(text, number.start(), table):
            continue
        x = found.start("x") + past - number.end() - len(kept)  # back in `text`
        after, kept_after = removed.left(x + 1)
        if after == x + 1:
            if seen is text:
                continue  # nothing removed: read with the other "x"s
        else:
            seen = seen[: found.end("x")] + kept_after + text[after:]
        found = _LETTER_X.match(seen, number.start())
        if found is None:
            continue
        size = _GLUED_SIZE.match(seen, number.start()) if english else None
        if size is not None and size.start("x") == found.start("x"):
            yield x, _BY
        elif _times_x(
            seen,
            found,
            words["times"],
            table.said_operators,
            table.words.decimal,
            table.compared,
            english=english,
            editions=editions,
        ):
            yield x, words["times"]


def _around_decimals(
    text: str, start: int, end: int, reads: str, table: _Table
) -> Iterator[Reading]:
    """A unit expression's reading, in one piece or, where a decimal power stands inside it,
    in the pieces before and after that power's number, which the numbers step reads:
    "m^-1,5/s" is "pro Meter hoch ", its "1,5" and " pro Sekunde" (#2285)."""
    numbers = _DECIMAL_POWER[table.words.decimal].finditer(text, start, end)
    for piece in reads.split(_NUMBER_HERE):
        number = next(numbers, None)
        yield _reads(start, end if number is None else number.start("number"), piece)
        if number is not None:
            start = number.end()


def _reads(start: int, end: int, words: str) -> Reading:
    return Reading(start, end, words, UnitStep.category)


# a word for "about" right before a "~", printed or as the abbreviations step reads it
_ABOUT_BEFORE = re.compile(
    r"(?<!\w)(?:[Aa]bout|[Rr]oughly|[Aa]pproximately|[Aa]pprox\.|[Aa]round|[Cc]irca|[Cc]a\.|[Ee]twa|[Zz]irka"
    r"|[Uu]ngef\u00e4hr|[Rr]und)[ \u00a0]\Z"
)


def _symbol(text: str, position: int, word: str, *, before_number: bool = False) -> Reading:
    """One symbol read as a word, with a space on each side where it is glued; before a
    number ("~.5") the space after it is always put in."""
    before = text[position - 1 : position]
    after = text[position + 1 : position + 2]
    # what stands before a glued "by" is an inch sign, no opening quote: "5\"x7\"" (#3109)
    opens = before in _OPENING and word != _BY
    lead = " " if before and not before.isspace() and not opens else ""
    closing = "" if before_number else _CLOSING
    trail = " " if after and not after.isspace() and after not in closing else ""
    if _HYPHEN_LINE_END.match(text, max(0, position - 2), position):
        # a symbol after a line-end hyphen ("11-", a break, then the times sign): the line
        # break goes with it, read as a space, so the line-end hyphen step does not find
        # "11-\nmal" on a second run and join it
        return _reads(position - 1, position + 1, f" {word}{trail}")
    return _reads(position, position + 1, lead + word + trail)


_POINT_NUMBER = re.compile(r" \.\d")
_HYPHEN_LINE_END = re.compile("[-\u2010\u2011]\n\\Z")


def _single(text: str, position: int, char: str) -> bool:
    """True unless the symbol is doubled ("××"), which is not one operator."""
    return text[position - 1 : position] != char and text[position + 1 : position + 2] != char


def _without_overlaps(found: Iterator[Reading]) -> list[Reading]:
    """The readings in order, each that overlaps an earlier one left out (a guard: the rules
    above do not overlap, but one bad edit would cost the step every edit of the run)."""
    kept: list[Reading] = []
    for reading in sorted(found, key=lambda r: (r.start, r.end)):
        if not kept or kept[-1].end <= reading.start:
            kept.append(reading)
    return kept


@cache
def _compiled(language: str) -> _Table | None:
    """The language's unit list compiled for matching, or None if it has none."""
    listed = units(language)
    if listed is None:
        return None
    by_form = {form: unit for unit in listed.units for form in unit.printed}
    forms = sorted(by_form, key=len, reverse=True)
    # "a 90\u00b0 C\u2013H angle": a bond, no degrees Celsius (#3067)
    pattern = re.compile(
        "|".join(
            re.escape(form) + (r"(?![\u2013\u2014=-][A-Z])" if form[1:2] == " " else "")
            for form in forms
        )
    )
    magnitudes = sorted(listed.magnitudes, key=len, reverse=True)
    magnitude = re.compile("|".join(map(re.escape, magnitudes)) or r"(?!)")
    number = _NUMBER_DECIMAL_COMMA if listed.decimal == "," else _NUMBER
    wording = wording_for(language)
    german = language.split("-", 1)[0].lower() == "de"
    english = language.split("-", 1)[0].lower() == "en"
    said_words = (
        sorted(set(words_of("statistics", "de").signs.values()), key=len, reverse=True)
        if german
        else _said_operators_en()
    )
    said = re.compile("|".join(map(re.escape, said_words)))
    marked = marked_symbols("de" if german else "en")
    kept = re.compile(f"{FILE_NUMBER_DE}|{marked}" if german else marked)
    per_words = _PER_WORDS.get(language.split("-", 1)[0].lower(), ())
    per_word = re.compile(rf"(?<![\w-])(?:{'|'.join(per_words)}) " if per_words else r"(?!)")
    standalone_forms = sorted(
        (form for form in _STANDALONE_DEGREES if form in by_form), key=len, reverse=True
    )
    standalone = re.compile("|".join(map(re.escape, standalone_forms)) or r"(?!)")
    return _Table(
        listed,
        by_form,
        pattern,
        magnitude,
        number,
        _label_list(
            (*listed.label_joins, *((RANGE_TO_EN,) if english else ())), listed.decimal == ","
        ),
        _label_list((*listed.label_joins, wording.range_to)),
        frozenset((wording.reference.lower(), wording.references.lower())),
        re.compile(rf"\s{RANGE_TO_EN}\s") if english else re.compile(r"(?!)"),
        said,
        kept,
        language.split("-", 1)[0].lower(),
        per_word=per_word,
        compared=re.compile(r"(?!)") if german else _compared_en(by_form),
        letters=frozenset(f for f in by_form if len(f) == 1 and f.isascii() and f.isalpha()),
        source_page=_source_page(language, wording.range_to),
        standalone=standalone,
    )


def _source_page(language: str, range_to: str) -> re.Pattern[str]:
    """`_Table.source_page` in the words the citations step reads a page with (#2162)."""
    cited = CITATION_WORDS.get(language.split("-", 1)[0].lower())
    if cited is None:
        return re.compile(r"(?!)")
    page, pages = map(re.escape, cited.page_words)
    to = re.escape(range_to)
    return re.compile(rf"(?<![\w.,])(?P<source>\d+),\s+(?i:{page}|{pages}(?:\s+\d+\s+{to})?)\s+\Z")


# a minus typed as a hyphen is read before the units step: `typed_minus`
_MINUS_AFTER = re.compile(r" minus (?:\d|[a-zA-Z](?!\w)|\()")
# ... but not the unit of a number: German "2 s minus 3x" is "2 Sekunden minus 3 mal"
_MINUS_BEFORE = re.compile(
    r"(?:[\d)\]]|(?<!\w)(?:(?<!\d[ \u00a0])[a-zA-Z]|[eijknpqrvwxyz])) minus \Z"
)


@cache
def _minus_said_en() -> re.Pattern[str]:
    minus = re.escape(words_of("numbers", "en").signs["\u2212"])
    return re.compile(rf"(?<![\w-]){minus}\s*\Z")


@cache
def _minus_said_after_en() -> re.Pattern[str]:
    minus = re.escape(words_of("numbers", "en").signs["\u2212"])
    return re.compile(rf"\s+{minus}\s+\.?\d")


@cache
def _plus_or_before_en() -> re.Pattern[str]:
    """The statistics step's reading of "±" less the numbers step's word for a minus sign at
    its end ("plus or minus" less "minus"), any white space between its words; or its first
    word before a slash, a glued dash or a Unicode hyphen ("plus/", "plus-")."""
    minus = words_of("numbers", "en").signs["\u2212"]
    plus_or = words_of("statistics", "en").signs["\u00b1"].removesuffix(minus).split()
    rest = r"\s+".join(map(re.escape, plus_or[1:]))
    return re.compile(
        rf"{re.escape(plus_or[0])}(?:\s+{rest}\s+|\s*/\s*|[\u2010\u2011\u2013\u2014])\Z",
        re.IGNORECASE,
    )


@cache
def _power_said(language: str) -> re.Pattern[str] | None:
    said = words_of("numbers", language).signs
    if "^" not in said:
        return None
    power, minus = re.escape(said["^"]), re.escape(said["\u2212"])
    return re.compile(rf"(?<![\w-]){power} (?:{minus} )?\Z")


@cache
def _power_base(language: str) -> re.Pattern[str] | None:
    """A number and the numbers step's words for a power after it, up to its exponent: the
    "10 to the power of " of "10 to the power of 3"."""
    said = words_of("numbers", language).signs
    if "^" not in said:
        return None
    power, minus = re.escape(said["^"]), re.escape(said["\u2212"])
    return re.compile(rf"(?<![\w.,/-])\d+(?:[.,]\d+)* {power} (?:{minus} )?\Z")


@cache
def _out_of(language: str) -> re.Pattern[str] | None:
    out_of = words_of("numbers", language).signs.get("/")
    return re.compile(rf"(?<![\w.,])\d{{1,3}} {re.escape(out_of)} \Z") if out_of else None


@cache
def _said_operators_en() -> tuple[str, ...]:
    signs = words_of("statistics", "en").signs
    return tuple(sorted({signs[sign] for sign in _SAID_SIGNS_EN}, key=len, reverse=True))


@cache
def _compared() -> str:
    """The statistics step's English words for "<" and ">", as one alternation."""
    signs = words_of("statistics", "en").signs
    return "|".join(re.escape(signs[sign]) for sign in ("<", ">"))


@cache
def _compared_after_en() -> re.Pattern[str]:
    return re.compile(_COMPARED_AFTER_EN.replace("{compared}", _compared()))


def words(language: str) -> Words:
    """The words the step says for its signs wherever it reads them (#1113): what a second
    run finds where "×", "≈", "~" and "∼" were printed; and its label words, after which a
    number is a label (#150)."""
    listed = units(language)
    if listed is None:
        return Words()
    said = listed.words
    read = {form for unit in listed.units for form in (unit.singular, unit.plural)}
    powered = set()
    for power in (said["square"], said["cubic"]):
        for form in read:
            powered.add(power + form.lower() if listed.joined_powers else f"{power} {form}")
    return Words(
        signs=MappingProxyType(
            {
                "\u00d7": said["times"],
                "\u2248": said["approximately"],
                "~": said["about"],
                "\u223c": said["about"],
            }
        ),
        labels=listed.labels,
        measures=frozenset(read | powered),
        ones=frozenset(word for by_gender in listed.ones.values() for word in by_gender.values()),
        per=_PER_WORDS.get(language.split("-", 1)[0].lower(), ()),
    )


def _compared_en(by_form: dict[str, Unit]) -> re.Pattern[str]:
    letters = "".join(sorted(f for f in by_form if len(f) == 1 and f.isascii() and f.isalpha()))
    signed = "".join(
        f"(?!(?<={re.escape(form[:-1])}){re.escape(form[-1])}\\b)"
        for form in sorted(by_form)
        if len(form) > 1 and _ASCII_LETTER.fullmatch(form[-1]) and not _WORD.match(form[-2])
    )
    return re.compile(
        _COMPARED_EN.replace("{units}", letters)
        .replace("{signed}", signed)
        .replace("{compared}", _compared())
    )


_ASCII_LETTER = re.compile("[A-Za-z]")
_WORD = re.compile(r"[\w.]")


def _boundary(text: str, position: int) -> bool:
    """True at the end of the text or before a character that cannot go on a word."""
    if position >= len(text):
        return True
    char = text[position]
    if char == "\u0338":
        return True  # the slash of "≠" written as two characters: the statistics step's sign
    if ACCENT_IN_A_WORD.match(text, position):
        return False
    return not (char.isalnum() or char == "_" or unicodedata.category(char).startswith("M"))


def _unit_after(
    text: str,
    number: re.Match[str],
    table: _Table,
    dashes: Sequence[int] = (),
    removed: Removed | None = None,
) -> tuple[int, int, str, str] | None:
    """The unit expression right after a number, or after the links and citations their
    steps remove right after it (`removed`): its span and reading, and the gender of the
    unit "1" is read with ("" if "1" stays as printed). `dashes` are where the English
    ranges' dashes start, in order."""
    end, apart = (number.end(), False) if removed is None else removed.past(number.end())
    found = _unit_after_quantity(text, number, end, table, dashes, apart)
    if found is not None and _numbers_a_source(text, number.start(), table):
        return None
    return found


def _numbers_a_source(text: str, start: int, table: _Table) -> bool:
    """True for a number after the word the citations step reads a numeric citation with, or
    in the list or range after it: "reference 12", "references 12, 13 and 14", "Quellen 2 bis
    6". It numbers a source, so a letter after it is no unit of it ("[12] A." is more likely
    an initial or a sentence start than amperes), on a first run, where the bracket hides the
    number, and on a second; a printed "Reference 3 kg" stays as printed too (#405). Nor is
    an "x" after it "times": "[1] x2" is "Reference 1 x2" on both runs (#1884). The page the
    citations step reads after a source's number is the source's too: "[12, p. 3]x" is
    "reference 12, page 3x" on both runs (#2162)."""
    page = table.source_page.search(text, max(0, start - _SOURCES_BACK), start)
    if page is not None:
        start = page.start("source")
    word = table.source_list.search(text, max(0, start - _SOURCES_BACK), start)
    if word is None:
        word = _WORD_BEFORE.search(text, max(0, start - 24), start)
    return word is not None and word.group(1).lower() in table.sources


_SOURCES_BACK = 256  # a long list of sources: "references 2, 5, 7 to 9, 11, ... and 31"


def _unit_after_quantity(
    text: str,
    number: re.Match[str],
    end: int,
    table: _Table,
    dashes: Sequence[int],
    apart: bool = False,
) -> tuple[int, int, str, str] | None:
    """`_unit_after` for a number that is a quantity, the text after it read from `end`;
    `apart` if white space stands between the number and `end`, before what is removed
    there, so what starts at `end` is not glued to the number."""
    gap = end
    while gap < len(text) and gap - end < 2 and text[gap] in _GAP:
        gap += 1
    spaced = apart or gap > end
    hyphen = not spaced and text[end : end + 1] == "-"
    start = end + 1 if hyphen else gap
    letter = _letter_after(text, number, end, gap if spaced else None, table)
    if _is_label(text, number.start(), table, dashes, letter):
        return None
    if _in_name(text, number.start()):
        return None
    out_of = _out_of(table.language)
    if out_of and out_of.search(text, max(0, number.start() - 16), number.start()):
        return None  # the numbers step's "17 out of 20" for "17/20", whose "20" no unit follows
    power_said = _power_said(table.language)
    if power_said and power_said.search(text, max(0, number.start() - 24), number.start()):
        return None
    # after a power printed in superscripts ("10⁴K") a glued letter reads as it does with a
    # space ("10⁴ K"), where the numbers step reads the power before it (#576; German, #815)
    exponent = number["exponent"] or ""
    powered = exponent[:1] not in ("", "^", "e", "E")
    if text[start + 1 : start + 2] in ("\u2609", "\u2299"):
        return None  # "5 L\u2609": the sun's luminosity, no litres (#2939)
    if table.language == "de" and _UNDER_THE_SKIN.match(text, start):
        return None
    if (
        table.language == "en"
        and _MILLIONS.match(text, start)
        and _POPULATION.search(text, max(0, number.start() - 16), number.start())
    ):
        return None
    if _LABEL_LETTER.match(text, number.start()) or (
        text[start : start + 1] == "d" and _DIMENSIONS.match(text, number.start())
    ):
        return None
    if table.language == "de" and _OF_A_CHILD.match(text, max(0, number.start() - 1)):
        return None
    if (years := _years_after(text, number, start, end, table)) is not None:
        return years
    if (
        table.language == "de"
        and _FRAMES.match(text, start)
        and not _exactly_one(text, number)
        and _DATIVE_BEFORE.search(text, max(0, number.start() - 24), number.start())
    ):
        return start, start + 3, (" " if start == end else "") + "Bildern pro Sekunde", ""
    if not apart and (rate := _rate_after(text, number, end, table)) is not None:
        return rate
    parsed = _expression(text, start, table)
    if table.language == "de" and (high := _HIGH.match(text, start)):
        parsed = _expression(text[: high.end("unit")], start, table)
    if parsed is not None:
        terms, stop = parsed
        first = terms[0].unit
        single = _single_letter(text[start:stop], first)
        glued = not spaced and not hyphen
        if (
            (single and glued and not powered and not _glued_unit(text, number, start, stop, table))
            or (single and not hyphen and _starts_compound(text, start, stop, table.language))
            or _word_not_unit(text, terms, stop, table.language)
            or PERCENT_POINTS.match(text, stop - 1)
            or _starts_abbreviation(text, start, stop, table.language)
            or _starts_chain(text, start, stop, table.language)
            or CALIBRATED.match(text, start)
            or _is_surname(text, number, start)
        ):
            parsed = None
        else:
            attributive = (
                (hyphen and table.words.hyphen_singular)
                or _after_article(text, number.start(), table)
                or (table.language == "en" and _A_RACE.match(text, stop) is not None)
                or (table.language == "en" and _sides_of_a_thing(text, number.start(), stop))
                or (
                    table.language == "en"
                    and len(terms) == 1
                    and _before_a_thing(text, number.start(), stop, first.singular)
                )
            )
            one = _exactly_one(text, number)
            if table.language == "en" and _IN_A_SIZE.search(
                text, max(0, number.start() - 8), number.start()
            ):
                one = False  # "3 \u00d7 2 \u00d7 1 cm" ends in "1 centimetres" (#3099)
            plural = not attributive and not one
            if text[stop - 1] == "." and (
                not text[stop:].strip() or opens_sentence(text, stop, table.language)
            ):
                # "nach 2 Std." at the end of a block keeps its full stop, and so does "2 Std.
                # Danach" before a sentence opener (#229); "2 Std. Fahrt" is one sentence
                stop -= 1
            reads = _reading(terms, plural, table)
            if attributive and len(terms) == 1 and reads.endswith("ion years"):
                reads = reads.removesuffix("s")  # "a 5-Myr gap" is "a 5-million year gap"
            gender = first.gender if one and not terms[0].per else ""
            compound = text[stop : stop + 1] == "-" and text[stop + 1 : stop + 2].isalpha()
            if hyphen and gender and text[stop : stop + 1] == "-":
                # "1-kg-Packung": "Ein-Kilogramm-Packung"; "1-m" alone starts no compound
                gender = _COMPOUND
            elif gender and compound and start > end:
                # "1 %-Hürde" as "1-%-Hürde": "Ein-Prozent-Hürde"; the space (a no-break
                # space too) becomes the compound's hyphen, so the edit starts at it (#233)
                return end, stop, f"-{reads}", _COMPOUND
            return start, stop, (" " if glued else "") + reads, gender
    if powered and not spaced:
        magnitude = table.magnitude.match(text, end)
        if magnitude and _boundary(text, magnitude.end()):
            # "10⁶M": after a power the letter is no "million"; set apart, it stays as printed
            # and a second run does not read "6M" as "6 million" (#576)
            return end, magnitude.end(), f" {magnitude.group()}", ""
    if not spaced and not number["exponent"]:
        magnitude = table.magnitude.match(text, end)
        if (
            magnitude
            and _boundary(text, magnitude.end())
            and not _starts_with_joint(text, magnitude.end())
            and not _in_address(text, number.start(), magnitude.end())
            and not _PICTURE_SIZE.match(text, number.start())
            and not _is_a_run(text, number.start())
            # "3k\u00b2" is "3k squared" to a second run: a letter with a power, no thousand
            and not _POWER_SAID.match(text, magnitude.end())
        ):
            words = table.words.magnitudes[magnitude.group()]
            return end, magnitude.end(), f" {words}", ""
    return None


# "(pop. 3.4 m)": millions, no metres (#2950)
_MILLIONS = re.compile(r"m(?![\w/^\u00b2\u00b3])")
_POPULATION = re.compile(r"\b[Pp]op(?:\.|ulation)\s(?:of\s)?\Z")
# "12 Pat. i. v., 8 s. c.": under the skin, no seconds (#2947)
_UNDER_THE_SKIN = re.compile(r"s\.\s?c\.(?!\s?\w\.)")
# "J." with its full stop where the sentence goes on is "Jahre", no joule: "12 J., 52 % w",
# "5 J. beobachtet" (#2664)
_YEARS_DE = re.compile(
    r"J\.(?=\s*[,;:)\]]|/\d|\s?[\u2013-]\s?\d+\s?J\.|\s+[(\u2013a-zäöüß]"
    r"|\s\d{1,2}\s?(?:Mon\.|Mo\.|M\.|Wo\.|Wochen?(?!\w)|Monaten?(?!\w)|Monat(?!\w)))"  # #3095
)
# ... and anywhere after a word that tells an age: "ü. 60 J.", "Alter 60 J." (#2687)
_AGE_BEFORE = re.compile(
    r"(?:(?<!\w)[üÜ]\.|(?<!\w)i\.\s?A\.\s?v\."
    r"|(?<!\w)(?:Alter|Altersgruppe|[Ää]lter als|[Jj]ünger als)"
    r"(?:\s+(?:von|ab|über|unter|bis))?)\s+(?:\d{1,2}\s?(?:[\u2013-]|bis)\s?)?\Z"
)
# ... or in a sentence about people: "Kinder von 3-5 J." (#2779)
_PEOPLE_BEFORE = re.compile(
    r"\b(?:Kinder[ns]?|Jugendlichen?|Patient(?:en|innen)?|Personen|Proband(?:en|innen)|Männern?"
    r"|Frauen|Mädchen|Jungen|Erwachsenen?|Teilnehmer(?:n|innen)?)\b(?:[^.;:!?]|\bJ\.(?=\s[a-z])){0,40}\Z"
)
# ... or after "ab", "M =" or a range, where no energy is told: "ab 18 J.", "18-65 J." (#2832)
_AGE_LIKELY = re.compile(
    r"(?:(?<!\w)(?:[Aa]b|[Uu]nter|[Üü]ber|[Bb]is|[Mm]it|[Nn]ach|[Ss]eit|[Vv]or)\s+|(?<!\w)(?:M|MW|Mdn)\s?=\s?"
    r"|(?<!\w)(?:Median|Mittel|Durchschnitt|Schnitt)\s"
    r"|(?<![\w.,])(?:[1-9]\d|\d{1,2}\s?J\.)\s?[\u2013-]\s?)\Z"
)
_ENERGY = re.compile(
    r"(?i:energie|schock|puls|stoß|defibrill|laser|dosis|dosen|arbeit|wärme|joule)"
)
_DATIVE_BEFORE = re.compile(
    r"\b(?:(?:[Vv]on|[Ii]n|[Mm]it|[Nn]ach|[Ss]eit|[Vv]or|[Aa]b|[Bb]ei|[Uu]nter|i\.\s?A\.\s?v\.)\s+(?:\d+\s?(?:[\u2013-]|bis|und|oder)\s?)?"
    r"|[Zz]wischen\s+\d+\s+und\s+)\Z"
)


# "mit 60 fps": the one unit whose plural takes an "n" there (#3028)
_FRAMES = re.compile(r"fps(?!\w)")
# "nach 30 J. Krieg": what filled the years, where no new sentence starts (#2947)
_YEARS_FILLED = re.compile(rf"J\.(?={FILLED})")


# "5;11 J.": years and months, which the abbreviations step reads (#2986)
_OF_A_CHILD = re.compile(r"(?<=\d);\d\d?\sJ\.")


# "the 5 cm bar", "50 mL tubes", "the 12 h light cycle": a thing after a unit, which is said in
# the singular then; a time only before a word for a span, since "after 5 min samples were
# taken" says how long, and none right after "at 5 cm", "within", "to" or "by" (#3026)
_THING = re.compile(
    r"\s(?:f/\d(?:[.,]\d)?\s)?(?:thick\s|long\s|wide\s|steel\s|glass\s|plastic\s|copper\s|light\s|dark\s)?"
    r"(?:bar|rod|plate|tube|pipe|wire|cable|slab|beam|disc|disk|block|cube|sphere|bead|needle"
    r"|syringe|flask|vial|bottle|beaker|cuvette|column|filter|pellet|aliquot|sample|tablet"
    r"|capsule|scanner|magnet|objective|slice|hole|board|plank|nail|screw|bolt|mirror|laser"
    r"|particle|nanoparticle|voxel|lamp|bulb|battery|dish|lens)(?:s|es)?(?!\w)"
)
_SPAN = re.compile(
    r"\s(?:(?:light|dark|light/dark|light-dark|incubation|recovery|exposure|time)\s)?"
    r"(?:cycle|interval|period|window|shift|incubation|half-life)s?(?!\w)"
)
_HOW_FAR = frozenset(("at", "within", "to", "by", "after", "than"))
_TIMES = frozenset(
    ("second", "minute", "hour", "day", "week", "month", "year", "millisecond", "microsecond")
)


def _before_a_thing(text: str, start: int, stop: int, unit: str) -> bool:
    """True where the quantity from `start` to `stop` says which thing follows: "two 12 mm
    bars"."""
    if unit in _TIMES:
        return _SPAN.match(text, stop) is not None
    if _THING.match(text, stop) is None:
        return False
    word = _WORD_BEFORE.search(text, max(0, start - 24), start)
    return word is None or word.group(1).lower() not in _HOW_FAR


# "a 12 mm bar": a rod, no pressure; "83 cm\u00b3 bar" is one (#3026)
_A_BAR = re.compile(r"\sbars?(?![\w/\u00b7\u22c5^])")
_LENGTHS = frozenset(("metre", "centimetre", "millimetre", "micrometre", "nanometre", "inch"))

# "the 4 \u00d7 100 m relay", "the 10 m platform" (#2988)
_A_RACE = re.compile(
    r"\s(?:relay|platform|springboard|sprint|dash|hurdles|freestyle|butterfly|backstroke"
    r"|breaststroke|medley|final|heat|race|steeplechase|pool)(?!\w)"
)


def _years_after(
    text: str, number: re.Match[str], start: int, end: int, table: _Table
) -> tuple[int, int, str, str] | None:
    """The German "J." at `start`, after the number ending at `end`, read "Jahre"."""
    if table.language != "de":
        return None
    aged = _AGE_BEFORE.search(text, max(0, number.start() - 24), number.start())
    if aged is None and re.fullmatch(r"\d{1,2}", number.group()):
        people = _PEOPLE_BEFORE.search(text, max(0, number.start() - 64), number.start())
        aged = None if people is None or _ENERGY.search(people.group()) else people
    if aged is None and re.fullmatch(r"\d{1,2}(?:,\d+)?", number.group()):
        aged = _AGE_LIKELY.search(text, max(0, number.start() - 24), number.start())
        aged = None if _ENERGY.search(text, max(0, number.start() - 64), start + 16) else aged
    years = (
        _YEARS_DE.match(text, start)
        or YEARS_SPENT.match(text, start)
        or (
            aged and (_YEARS_FILLED.match(text, start) or re.compile(r"J(?=\.)").match(text, start))
        )
    )
    if not years:
        return None
    one = _exactly_one(text, number)
    dative = _DATIVE_BEFORE.search(
        text, max(0, number.start() - 24), number.start()
    ) or under_an_age(text, number.start())
    words = "Jahr" if one else "Jahren" if dative else "Jahre"
    return start, years.end(), (" " if start == end else "") + words, "n" if one else ""


# what a number's glued slash may stand before to make a rate, beside a unit of two letters or
# more or with a power: a letter alone may name a part ("3/a", "5/m"), and a word of time is no
# unit after a number ("5 day")
_RATE_LETTERS = frozenset({"s", "h", "l", "L"})
_RATE_WORDS = {
    "en": re.compile(r"(?:day|week|month|year|hour|minute|second)(?![\w-])"),
    "de": re.compile(r"(?:Tag|Woche|Monat|Jahr|Stunde|Minute|Sekunde)(?![\w-])"),
}


# ... and in maths a lone letter or one after a mu is a constant: "a step of 1/L",
# "\u03ba = 1/\u03bcg"
def _may_be_maths(text: str, number: re.Match[str], start: int) -> bool:
    """True if the letters at `start`, after the slash, may be constants of a formula: a lone
    letter or a mu's, unless a power stands before the slash ("10^9/L") or a number of two
    digits or more ("24/h")."""
    if not (
        text[start] in "\u00b5\u03bc"
        or _boundary(text, start + 1)
        # "O(1/N\u00b2)", "1/L\u00b2": no one squares a newton, a litre or a day (#3102)
        or text.startswith(("N\u00b2", "l\u00b2", "L\u00b2", "d\u00b2"), start)
    ):
        return False
    if number["exponent"]:
        return False
    return len(re.sub(r"\D", "", number.group())) < 2


# "5000 1/min", how many turns a minute has, whose "1" counts nothing (#2968)
_ONE_PER = re.compile(r"(?<=\d\d[ \u00a0])1/(?=(?:min|s|h)(?![\w/^\u207a\u207b-]))")


def _rate_after(
    text: str, number: re.Match[str], end: int, table: _Table
) -> tuple[int, int, str, str] | None:
    """A slash glued between the number ending at `end` and a unit, read "per" / "pro" with
    the unit: "72/min" is "72 per minute", as "72 min⁻¹" is (#2666)."""
    if text[end : end + 1] != "/":
        return None
    per, start = table.words.words["per"], end + 1
    if _ONE_PER.match(text, number.start()) and (one := _unit_after_per(text, start, table)):
        return number.start(), one[1], f"{per} {one[2]}", ""
    words = _RATE_WORDS.get(table.language)
    if words is not None and (word := words.match(text, start)) is not None:
        return end, word.end(), f" {per} {word.group()}", ""
    letters = table.pattern.match(text, start)
    if letters is None or _may_be_maths(text, number, start):
        return None
    if letters.group() == "L" and _boundary(text, letters.end()):
        # a litre, where "pro A" may be a letter's name (`_unit_after_per`)
        return end, letters.end(), f" {per} {table.by_form['L'].singular}", ""
    found = _unit_after_per(text, start, table)
    if found is None:
        return None
    _, stop, reads = found
    if stop - start == 1 and letters.group() not in _RATE_LETTERS:
        return None
    return end, stop, f" {per} {reads}", ""


def _unit_after_per(text: str, start: int, table: _Table) -> tuple[int, int, str] | None:
    """A unit right after "per" / "pro" / "je" with no number before it, read in the singular:
    "per m²" is "per square metre", "je kg" "je Kilogramm" (#230, D-646). A single capital
    letter ("pro A") and a unit that starts a hyphenated word ("pro A-Gruppe") stay."""
    parsed = _expression(text, start, table, after_per=True)
    if parsed is None:
        return _raised_after_per(text, start, table)
    terms, stop = parsed
    if text[start:stop] == "a":
        return None  # "per a given area": the article, no year (#2958)
    # a single capital ("pro A") is never read here, so neither is "A" as a word ("1 A note");
    # a power ends the unit before a hyphen ("per m^4-x", "pro m²-Gruppe"), as a second run
    # reads it after the power's words (#2174, #2249)
    hyphenated = text[stop : stop + 1] == "-" and not _POWER_END.search(text[start : stop + 2])
    # ... nor a single capital with a power that has no word of its own ("per A^4" is "per A
    # to the power of 4", the numbers step's, as before #2176): a second run would read
    # "per A^4 to 3" for "per A^4:3", whose power the first run leaves before the colon
    # A decimal power counts as one with no word of its own, but a negative one reads as
    # "^-1" to "^-3" do ("pro A^-1,5" is "pro Ampere hoch minus 1 Komma 5", as a second run
    # reads "pro A^-1 Komma 5", #2175)
    letters = table.pattern.match(text, start)
    capital = (
        letters is not None
        and _capital(text, start, letters.end())
        and (terms[0].power > 3 or (terms[0].power == 0 and not terms[0].per))
    )
    if _capital(text, start, stop) or hyphenated or capital:
        return None
    if text[stop - 1] == "." and (
        not text[stop:].strip() or opens_sentence(text, stop, table.language)
    ):
        stop -= 1  # "pro Std." at a sentence end keeps its full stop
    return start, stop, _reading(terms, False, table, after_per=True)


# a superscript power with no word of its own on a unit letter, which the numbers step reads
# as that letter's power: "per m⁵" is "per m to the power of 5" there; not before a ratio's
# colon, which a second run would read after the power's words ("per m⁵:3")
_RAISED = re.compile(f"(?P<exp>{SUPER})(?![\\w{SUPERSCRIPTS}]|:\\d)")


def _raised_after_per(text: str, start: int, table: _Table) -> tuple[int, int, str] | None:
    """A unit letter with a superscript power right after "per" / "pro" / "je", read with
    its power: "per m⁵" is "per metre to the power of 5", as a second run reads it after the
    numbers step read the power on the letter (#2174, D-577). Only a letter: that step reads
    no superscript on a longer unit ("per km⁵" stays as printed), and a single capital stays
    ("pro A⁵"), as after "per" anywhere."""
    match = table.pattern.match(text, start)
    if match is None or len(match.group()) != 1 or _capital(text, start, match.end()):
        return None
    found = _RAISED.match(text, match.end())
    if found is None:
        return None
    unit = table.by_form[match.group()]
    raised = words_of("numbers", table.language).signs["^"]
    return start, found.end(), f"{unit.singular} {raised} {exponent_words(found['exp'])}"


_COMPOUND = "compound"  # instead of a gender: "1" starts a hyphenated compound


def _one(text: str, number: re.Match[str], table: _Table, gender: str) -> str | None:
    """The word read for a "1" before a unit in a language that says it by gender: "ein
    Kilogramm", "eine Sekunde", "nach einer Stunde", "für einen Meter"; None without a sign
    rule ("−1 °C" stays "minus 1") or a list of such words."""
    ones = table.words.ones
    sign = text[number.start() - 1 : number.start()]
    if not ones or (sign and sign in _SIGNS):
        return None
    if gender == _COMPOUND:  # the uninflected word, with a capital as it starts the compound
        word = ones["nominative"]["n"]
        return word[:1].upper() + word[1:]
    word = _WORD_BEFORE.search(text, max(0, number.start() - 24), number.start())
    before = word.group(1).lower() if word else ""
    case = "nominative"
    if before in table.words.dative:
        case = "dative"
    elif before in table.words.accusative:
        case = "accusative"
    elif sign in ("<", " ") and table.language == "de" and under_an_age(text, number.start()):
        case = "dative"  # "Kinder <1 J." is "unter einem Jahr" (#2937)
    return ones.get(case, ones["nominative"])[gender]


def _starts_abbreviation(text: str, start: int, stop: int, language: str) -> bool:
    """True if an abbreviation the abbreviations step reads starts where the unit would and
    runs past it and a full stop: the "s" of "0,05 s. u." is no "Sekunde", since a lower-case
    "u." after the full stop ends no sentence and a second run finds "siehe unten" there
    (#1370). "0,05 s. Und dann." keeps its unit: there the step reads "s." alone."""
    found = first_from(readings_of("abbreviations", text, language), start)
    return found is not None and found.start == start and found.end > stop + 1


# a full stop, one letter and a full stop: the next link of a dotted chain ("s.u.a.")
_CHAIN_LINK = re.compile(r"\.[^\W\d_]\.")
_SEE_CHAIN = re.compile(SEE_CHAIN_DE)


def _starts_chain(text: str, start: int, stop: int, language: str) -> bool:
    """True if a unit of one letter starts a dotted chain of letters: "5 s.u.a." and "5 m.w.N."
    are no "Sekunden" or "Meter", whether the abbreviations step knows the chain or not, since
    a second run reads a chain it knows after the unit's words, and an expansion it does not
    know would be a guess (#2080, D-57, D-577). "5 s.Und" is no chain and keeps its unit. The
    German "s. u. a." is one printed with spaces too (#2268)."""
    if language == "de" and _SEE_CHAIN.match(text, start):
        return True
    return stop - start == 1 and _CHAIN_LINK.match(text, stop) is not None


# "221B Baker St.", "Room 12B": the letter is part of the house's or room's number (#2776)
_ROOM = re.compile(
    r"(?<!\w)(?:Room|Rooms|Rm\.|Apt\.|Apartment|Flat|Suite|Gate|Seat|Building|Block|Route|Highway"
    r"|Exhibit|Raum|Zimmer|Haus|Hausnummer|Gebäude|Block|Platz)\s\Z"
)
_STREET = re.compile(
    r"\s(?:[A-Z][a-z]+\s){1,3}(?:St|Street|Rd|Road|Ave|Avenue|Lane|Drive|Square|Boulevard|Blvd|Court"
    r"|Terrace|Place)(?!\w)"
)


# "She ran a 5K in 17:15", "the 10K": a race of 5 kilometres, no thousand (#3044)
_A_RUN_BEFORE = re.compile(
    r"\b(?:ran|runs?|running|won|wins?|finish(?:ed|es)?|jogged|raced?|completed?|walked|entered|PB|PR)"
    r"\s(?:(?:an?|the|his|her|their|my|our|first|second|another|last|local|annual|charity|for)\s){0,3}\Z"
    r"|\ba\s\d{1,2}[kK]\s(?:and|or)\s(?:an?\s)?\Z"  # "a 5k and a 10k" (#3103)
)
_A_RUN = re.compile(
    r"(?:[358]|1[05]|2[05]|50|100)[kK](?=[.,;:)!?]|\s*\Z"
    r"|\s(?:in|on|at|and|or|for|with|by|last|this|yesterday|today|every|before|after|then)(?!\w))"
)


def _is_a_run(text: str, start: int) -> bool:
    before = _A_RUN_BEFORE.search(text, max(0, start - 45), start)
    return before is not None and _A_RUN.match(text, start) is not None


def _in_address(text: str, start: int, end: int) -> bool:
    """True for a number and its letter in an address, no "thousand" or "billion"."""
    return bool(_ROOM.search(text, max(0, start - 16), start) or _STREET.match(text, end))


# "a 4K display", "filmed in 8K": how fine a picture is, no thousand (#3028)
_PICTURE_SIZE = re.compile(
    r"(?<![\w$\u20ac\u00a3.,-])(?:[24568]|1[026])K(?:"
    r"[ \u00a0-](?:(?:Ultra|UHD|HDR|OLED|LED|LCD|native|external|curved|and|or|[24568]K)[ \u00a0])*"
    r"(?:displays?|screens?|monitors?|televisions?|TVs?|videos?|cameras?|resolutions?|footage|films?"
    r"|movies?|stream(?:s|ing)?|recordings?|projectors?|images?|pictures?|UHD|Blu-ray|content)(?!\w)"
    r"|(?<=(?<!\d)5K)[ \u00a0-](?:run|runs|race|races|walk)(?!\w)"  # and a run of 5 kilometres
    r"|(?<=10K)[ \u00a0-](?:run|runs|race|races|walk)(?!\w)"
    r"|[ \u00a0]at[ \u00a0]\d{2,3}[ \u00a0]?"  # "4K at 60 hertz" (#3081)
    r"(?:Hz|hertz|fps|frames[ \u00a0]per[ \u00a0]second)(?!\w)"
    r"|(?:(?<=\b[Ii]n[ \u00a0][48]K)|(?<=\b[Rr]esolution[ \u00a0]of[ \u00a0][458]K)"  # (#3058)
    r"|(?<=\b[Ii]n[ \u00a0][48]K[ \u00a0]and[ \u00a0][48]K)"
    r"|(?<=\b[Ii]n[ \u00a0][48]K[ \u00a0]or[ \u00a0][48]K))"
    r"(?=[.,;:)]|\Z|[ \u00a0](?:at|and|or|with|on)[ \u00a0]))"
)
# "in 2019 Ma et al.", "12 Ma J, Li K": the surname, no million years (#2923)
_SURNAME = re.compile(
    r"Ma(?:,?\s(?:et\sal|[A-ZÄÖÜ](?!P(?!\w))|(?:and|und|&)\s[A-ZÄÖÜ])|,\s[A-Z]\.|\s?\((?:19|20)\d\d)"
)


def _is_surname(text: str, number: re.Match[str], start: int) -> bool:
    """True for "Ma" after a year or before what follows an author's name."""
    if not re.compile(r"Ma(?!\w)").match(text, start):
        return False
    return bool(re.fullmatch(r"(?:19|20)\d\d", number.group()) or _SURNAME.match(text, start))


def _starts_with_joint(text: str, at: int) -> bool:
    """True if a unit joint follows ("5K/s" is a unit, not "5 thousand"); False at the end."""
    return at < len(text) and text[at] in _UNIT_JOINTS


def _in_name(text: str, start: int) -> bool:
    """True for a number that ends a name joined by a hyphen ("COVID-19", "GPT-3")."""
    return text[start - 1 : start] == "-" and text[start - 2 : start - 1].isalpha()


def _word_not_unit(text: str, terms: list[_Term], stop: int, language: str) -> bool:
    """True for a lone unit that is also a word, before a word in lower case ("1 A note"), but
    not before a sign the statistics step says with a capital: "3 A \u03b7\u00b2" is "3 Ampere
    Eta-Quadrat" (#2860)."""
    return (
        len(terms) == 1
        and terms[0].unit.not_before_word
        and terms[0].power == 1
        and text[stop : stop + 1] == " "
        and text[stop + 1 : stop + 2].islower()
        and not text.startswith(("http://", "https://", "www."), stop + 1)  # a link goes
        and not (
            text[stop + 1] >= "\u0370"
            and (said := first_from(readings_of("statistics", text, language), stop + 1))
            is not None
            and said.start == stop + 1
            and said.words[:1].isupper()
        )
    )


# "2 K-means runs", "4 N-terminal sites", "5 K-12 schools" (#2732): in English a capital before a
# hyphen and a word names something, save before a measure's own words ("a 12 V-battery"); a small
# letter is a measure ("10 s-window", "5 m-1") save in a few names. German writes "12 V-Batterie"
_LETTER_COMPOUND = {
    "en": re.compile(
        r"[A-Z]-(?!(?:long|thick|wide|high|deep|tall|batter(?:y|ies)|suppl(?:y|ies)|sources?"
        r"|bulbs?|lamps?|fuses?|lasers?)(?!\w))[^\W\d_]"
        r"|K-12(?!\w)|W-2(?!\w)|g-forces?(?!\w)|s-(?:orbitals?|blocks?|waves?)(?!\w)"
    ),
    "de": re.compile(r"[A-Z]-(?:Klassen?|Fragen?|Modelle?n?|Dur|Moll)(?!\w)"),
}


def _starts_compound(text: str, start: int, stop: int, language: str) -> bool:
    """True for one letter that starts a compound of its own after a number."""
    pattern = _LETTER_COMPOUND.get(language)
    return stop - start == 1 and pattern is not None and pattern.match(text, start) is not None


# "Standards 71B (1967)", "2004, 2005k)", "SOCS 308-250B" and "Newman. 2001 A Fast Algorithm"
# (#3039): a journal's volume, a source's year, a course and a title, no billion and no ampere
_LABEL_LETTER = re.compile(
    r"\d{1,3}[A-Z]\s?\((?:1[5-9]|20)\d\d\)"
    r"|(?<=,\s)(?:19|20)(?!00)\d\dk(?=[.;)\]}]|\Z)"
    r"|(?<=\d\d-)\d{3}[A-Z](?!\w)"
    r"|(?:1[5-9]|20)\d\d\sA\s[A-Z][a-z]"
)
# "a 1-d array", "0-d or 1-d": dimensions, no days (#3039)
_DIMENSIONS = re.compile(
    r"0-d(?!\w)|(?<=0-d\sor\s)1-d(?!\w)|[1-4]-d(?:(?:,|,?\s(?:and|or|to))\s[1-4]-d)*\s(?:\w+\s)?(?:arrays?|vectors?|tensors?"
    r"|convolutions?|histograms?|lattices?|grids?|spaces?|objects?|sequences?|signals?|images?)(?!\w)"
)

# "It took 0.2s", "a 5.2V supply", "2h later", "within 30s" (#3034): a letter glued to a number
# names a part ("Fig. 2h") or a decade ("the 30s") unless the number has a decimal point, or a
# word beside it tells a time. "0.3g" may be an acceleration, so grams are of something
_GLUED_OF = re.compile(
    r"[ \u00a0](?:of|each|per)[ \u00a0](?!(?:the[ \u00a0])?(?:accel|grav|ground))"
)
_GLUED_AFTER = {
    "en": re.compile(
        r"(?:[ \u00a0-](?:later|earlier|ago|timeouts?|delays?|intervals?|incubations?|exposures?"
        r"|pulses?|windows?|pauses?|epochs?|long|longer|shorter|apart|at[ \u00a0]\d))(?!\w)"
    ),
    "de": re.compile(r"[ \u00a0](?:später|früher|lang|bei[ \u00a0]\d|Pause|Dauer)(?!\w)"),
}
_GLUED_BEFORE = {
    "en": re.compile(
        r"(?<!\w)(?:[Ww]ithin|[Aa]fter|[Ee]very|took|takes?|lasted|lasts?|lasting|waited|waits?"
        r"|(?:at|for)[ \u00a0](?:least|most|about|up[ \u00a0]to)"
        # "after ~5h": the sign is read "about", which a second run finds there (#3059)
        r"|(?P<loose>[Ff]or|[Aa]bout))[ \u00a0]\Z|(?<!\d)(?P<sign>[~\u223c])[ \u00a0]?\Z"
    ),
    "de": re.compile(
        r"(?<!\w)(?:[Nn]ach|[Ff]ür|[Aa]lle|[Bb]innen|[Ii]nnerhalb[ \u00a0]von|[Dd]auert(?:e|en)?"
        r"|[Ss]eit|[Vv]or|[Uu]nter|[Üü]ber|[Mm]indestens|[Hh]öchstens|etwa|rund|ca\.)[ \u00a0]\Z"
        r"|(?<!\d)[~\u223c][ \u00a0]?\Z"
    ),
}
_DECADE = re.compile(r"(?:1[5-9]|20)?[1-9]0")


def _glued_unit(text: str, number: re.Match[str], start: int, stop: int, table: _Table) -> bool:
    """True if the one letter glued to `number` is its unit for certain."""
    letter = text[start:stop]
    if re.fullmatch(r"\d+[.,]\d+", number.group()):
        return letter in "shVWL" or (letter == "g" and _GLUED_OF.match(text, stop) is not None)
    if letter not in "sh" or not number.group().isdecimal():
        return False
    if _GLUED_AFTER[table.language].match(text, stop):
        return True
    before = _GLUED_BEFORE[table.language].search(text, max(0, number.start() - 20), number.start())
    if before is None:
        return False
    decade = table.language == "en" and letter == "s" and _DECADE.fullmatch(number.group())
    return not (decade and (before["loose"] or before["sign"]))


def _single_letter(printed: str, unit: Unit) -> bool:
    """True if the expression starts with a unit of one ASCII letter ("m", "K")."""
    return any(
        len(form) == 1 and form.isascii() and printed.startswith(form) for form in unit.printed
    )


def _letter_after(
    text: str, number: re.Match[str], end: int, apart_at: int | None, table: _Table
) -> bool:
    """True if a letter follows a number: glued to it ("3B", "5km"), or set apart from a
    whole number (`apart_at`, where it starts) as a unit term of one letter alone ("3 s",
    "5 A."; not "5 m/s", "5 m²", "5 km", nor "2.5 s", as a decimal numbers no label)."""
    if apart_at is None:
        return text[end : end + 1].isalpha()
    if not number.group().isdigit() or not _LONE_LETTER.match(text, apart_at):
        return False
    parsed = _expression(text, apart_at, table)
    if parsed is None:
        return False
    terms, stop = parsed
    return (
        len(terms) == 1
        and terms[0].power == 1
        and _LONE_LETTER.fullmatch(text, apart_at, stop) is not None
    )


def _is_label(
    text: str, start: int, table: _Table, dashes: Sequence[int] = (), letter: bool = False
) -> bool:
    """True for a number after a label word, or in a list of labels after one: "Fig. 3B",
    "Figures 2B and 3B", "panels A, 2C or 3B". In a list past a range's dash, or the "to" the
    numbers step reads it with, the number is a label's only before a `letter` ("Figures 2–3B",
    "Figs. 1–3 s"): a unit set apart after it is read ("Sec. 3 – 2.5 m²", #617), on both runs
    (#1366)."""
    word = table.label_list.search(text, max(0, start - 64), start)
    if word is not None and (
        bisect.bisect_left(dashes, word.start()) < bisect.bisect_left(dashes, start)
        or table.label_range.search(text, word.start(), start)
    ):
        return letter and _names_a_label(word.group(1), table)
    if word is None:
        word = _WORD_BEFORE.search(text, max(0, start - 24), start)
    if word is None:  # a digit read alone: "Figure 0 point 5 0"
        return _label_point(text, start, table, dashes)
    if word.group(1) == "s." and text[word.start() - 1 : word.start()] == "/":
        return False  # "12 m/s. 65 kg": seconds, no "siehe" (#2958)
    return _names_a_label(word.group(1), table) or _label_point(text, start, table, dashes)


def _names_a_label(word: str, table: _Table) -> bool:
    """True for a label word; what follows a full stop inside the word counts too: a times
    sign, ".Figure 5", and its reading "times.Figure 5" both hold the label "Figure" (#253)."""
    lowered = word.lower()
    return lowered in table.words.labels or _AFTER_INNER_STOP.sub("", lowered) in table.words.labels


_AFTER_INNER_STOP = re.compile(r"\A.*\.(?=[^\W\d_])")
# the numbers step's English reading of a decimal point with trailing zeros: a label's parts
# whole ("Figure 2.10" is "Figure 2 point 10"), a value's digit by digit ("Figure 0.50" is
# "Figure 0 point 5 0"); German keeps a label number as printed
_POINT_AFTER_NUMBER = {"en": re.compile(r"(?<![\w.,])(?P<whole>\d[\d,]*) point (?:\d )*\Z")}


def _label_point(text: str, start: int, table: _Table, dashes: Sequence[int]) -> bool:
    """True for a number that ends the reading of a label number with a decimal part, which
    a second run finds: the unit after "Figure 2.10" stays as printed there, so it does after
    "Figure 2 point 10" too (#1377)."""
    pattern = _POINT_AFTER_NUMBER.get(table.language)
    found = pattern.search(text, max(0, start - 48), start) if pattern else None
    return found is not None and _is_label(text, found.start("whole"), table, dashes)


def _after_article(text: str, start: int, table: _Table) -> bool:
    word = _WORD_BEFORE.search(text, max(0, start - 24), start)
    return word is not None and word.group(1).lower() in table.words.articles


def _exactly_one(text: str, number: re.Match[str]) -> bool:
    """True for a number printed "1" (a sign may stand before it), not the end of a range."""
    if number.group() != "1":
        return False
    before = text[max(0, number.start() - 3) : number.start()].rstrip(" ")
    return not (before[-1:] in _DASHES and before[-2:-1].isdigit())


_X_AND_A_NUMBER = re.compile(r"[xX]\d")


class _UnsaidPower(Exception):
    """A unit's power that is left as printed with the whole expression it stands in."""


def _term(
    text: str, position: int, table: _Table, *, first: bool, per: bool
) -> tuple[_Term, int] | None:
    """One unit and its power at `position`: (term, end), or None; raises `_UnsaidPower` for
    a unit whose power is left as printed, and so its whole expression."""
    match = table.pattern.match(text, position)
    if match is None:
        return None
    unit = table.by_form[match.group()]
    end = match.end()
    power = 1
    mark = table.words.decimal
    if UNSAID_UNIT_POWER[mark].match(text, end):
        raise _UnsaidPower
    if charge_at(text, end):
        # The numbers step reads both raised characters in "1 cm²⁺" (#2839).
        return None if unit.per_only and not per else (_Term(unit, 1, per=per), end)
    if FRACTION_POWER.match(text, end):
        return _Term(unit, 1, per=per), end  # its power is the numbers step's (#2673)
    if (decimal := _DECIMAL_POWER[mark].match(text, end)) is not None:
        under = not per if decimal.group()[1] in _MINUS else per
        return _Term(unit, 0, per=under), decimal.end()
    caret = _CARET_POWER.match(text, end)
    exponent = int((caret["braced"] or caret["bare"]).replace("\u2212", "-")) if caret else 0
    if caret and exponent not in _POWERS.values():
        power, end = exponent, caret.end()
    elif found := _POWER.match(text, end):
        power, end = _POWERS[found.group()], found.end()
    elif found := _RAISED_NEGATIVE.match(text, end):
        power, end = -SUPERSCRIPTS.index(found["digit"]), found.end()
    elif _RAISED_MINUS.match(text, end):
        return None  # "cm⁻¹²", "s⁻⁵:3": never the unit without its power
    elif not first and (found := _PLAIN_NEGATIVE.match(text, end)):
        power, end = -int(found.group(1)), found.end()
    elif (
        match.group() in _RECIPROCAL
        and text[position - 1 : position] != "("  # "3 J/(kg-1)" is left as printed
        and (found := _FIRST_NEGATIVE.match(text, end))
    ):
        power, end = -1, found.end()
    elif (unit.length or (per and match.group() == "s")) and (
        found := _PLAIN_POWER.match(text, end)
    ):
        power, end = int(found.group()), found.end()
        if text[end : end + 1] == "^":
            raise _UnsaidPower  # "m2^3", a chain as "m^2^3" is
    # "5 m^2x86": the x after a caret power is read "times" before a number (#2860)
    if not _boundary(text, end) and not (caret and _X_AND_A_NUMBER.match(text, end)):
        return None
    term = _Term(unit, -power, per=not per) if power < 0 else _Term(unit, power, per=per)
    if unit.per_only and not term.per:
        return None  # "5 day" is left as printed
    return term, end


def _expression(
    text: str, start: int, table: _Table, *, after_per: bool = False
) -> tuple[list[_Term], int] | None:
    """Units joined by "/", "·", a space or negative exponents, from `start`; one that ends in
    a decimal power ends before its number. None too for one with a power that is not said
    (`UNSAID_UNIT_POWER`): it stays as printed whole, never read in part (#2281, #2285)."""
    try:
        found = _term(text, start, table, first=True, per=False)
        if found is None:
            return None
        terms, end = _joined_terms(text, *found, table)
    except _UnsaidPower:
        return None
    if all(term.power for term in terms):
        return terms, end
    # a decimal power's number stays where it is printed, so the words must keep the printed
    # order: "m^-1,5 J" would read "Joule" before it, and stays as printed
    ordered = terms[1:] if after_per and terms[0].per else terms
    if any(a.per and not b.per for a, b in pairwise(ordered)):
        return None
    last = _LAST_DECIMAL.search(text, start, end)
    return terms, end if last is None else last.start()


_PRICE_A_YEAR = re.compile(
    r"(?:\u20ac|(?<=EU)R|\$)/J(?!\w)(?:\.(?=\s[a-z\u00e4\u00f6\u00fc(]|[,;:)]))?"
)


def _joined_terms(text: str, first: _Term, end: int, table: _Table) -> tuple[list[_Term], int]:
    """The terms from `first` on, which ends at `end`, and where the last one ends."""
    terms = [first]
    while end < len(text):
        joint = text[end]
        if joint == "/" and text[end + 1 : end + 2] == "(":
            group = _group(text, end + 2, table)
            if group is None:
                break
            more, end = group
            terms += more
            continue
        if joint in _GLUED_JOINT:  # "3.6eV\u02daA": eV times angstrom, printed glued
            found = _term(text, end, table, first=False, per=False)
            if found is None:
                break
            term, end = found
            terms.append(term)
            continue
        if joint not in "/\u00b7\u22c5 ":
            break
        if (
            table.language == "en"
            and len(terms) == 1
            and first.power == 1
            and first.unit.singular in _LENGTHS
            and _A_BAR.match(text, end)
        ):
            break
        found = _term(text, end + 1, table, first=False, per=joint == "/")
        if found is None:
            break
        term, after = found
        if joint == "/" and (year := _PRICE_A_YEAR.match(text, end - 1)):
            # nobody pays by the joule: "60 \u20ac/J." is a year's price (#2970)
            term, after = replace(term, unit=table.by_form["Jahr"]), year.end()
        if joint == " " and term.power == 1 and not term.per and _capital(text, end + 1, after):
            break  # "5 m A": a capital letter after a space is not joined
        if joint == " " and _starts_chain(text, end + 1, after, table.language):
            break  # "10 mg s.c.": a short form's letter, no unit (#2757)
        terms.append(term)
        end = after
    return terms, end


def _group(text: str, start: int, table: _Table) -> tuple[list[_Term], int] | None:
    """The units inside "/(kg·K)", all after "per", and the end after ")"."""
    terms = []
    position = start
    while True:
        found = _term(text, position, table, first=not terms, per=True)
        if found is None:
            return None
        term, position = found
        terms.append(term)
        if text[position : position + 1] == ")":
            return terms, position + 1
        if text[position : position + 1] not in ("\u00b7", "\u22c5", " "):
            return None
        position += 1


def _capital(text: str, start: int, end: int) -> bool:
    return end - start == 1 and text[start].isascii() and text[start].isupper()


def _reading(terms: list[_Term], plural: bool, table: _Table, after_per: bool = False) -> str:
    """The words of a unit expression; `after_per` when it follows a printed "pro" / "je",
    so its first unit is said as one after "per" ("pro s²" is "pro Quadratsekunde") and a
    negative power on it as printed ("pro s⁻¹" is "pro Sekunde hoch minus 1")."""
    words = table.words.words
    joined = table.words.joined_powers
    signs = words_of("numbers", table.language).signs
    raised = signs["^"]
    # a decimal power's number follows its words, set apart from them (#2175)
    apart = " " if terms[-1].power == 0 else ""
    printed: list[str] = []
    if after_per and terms[0].per:
        # the printed per word is said, so the negative power right after it is read as
        # printed, with the numbers step's words: "per s⁻¹" is "per second to the power of
        # minus 1", never "per per second" (#2103, D-57)
        power, minus, first = raised, signs["\u2212"], terms[0]
        # a decimal power's number is the numbers step's, after these words (#2175)
        number = f" {first.power}" if first.power else "" if len(terms) == 1 else f" {_NUMBER_HERE}"
        printed = [f"{first.unit.singular} {power} {minus}{number}"]
        terms, after_per = terms[1:], False
    above = [term for term in terms if not term.per]
    below = [term for term in terms if term.per]
    counted = bool(above) and above[0].unit.magnitude and len(above) > 1
    said = printed + [
        _said(
            term,
            (plural or (counted and position > 0))
            and (position == len(above) - 1 or term.unit.magnitude),
            words,
            raised,
            joined,
            per=after_per and position == 0,
        )
        for position, term in enumerate(above)
    ]
    said += [f"{words['per']} {_said(term, False, words, raised, joined)}" for term in below]
    if apart:
        said[-1] = said[-1].removesuffix(f" {_NUMBER_HERE}")
    return " ".join(said) + apart


def _said(
    term: _Term,
    plural: bool,
    words: dict[str, str],
    raised: str,
    joined: bool = False,
    per: bool = False,
) -> str:
    """A term's words; a power with no word of its own after its unit, with the numbers
    step's words (`raised`), as a power after a number reads: "metres to the power of 4"."""
    name = term.unit.plural if plural else term.unit.singular
    if term.power == 1:
        return name
    if term.power == 0:  # a decimal one: its number follows, the numbers step's (#2175)
        return f"{name} {raised} {_NUMBER_HERE}"
    if term.power not in (2, 3):
        return f"{name} {raised} {term.power}"
    if term.unit.length or (
        joined and (term.per or per) and term.power == 2 and term.unit.square_after_per
    ):  # "pro Quadratsekunde" (#250, D-646)
        power = words["square" if term.power == 2 else "cubic"]
        # German writes it into one word: "Quadrat" + "Meter" is "Quadratmeter"
        return f"{power}{name[:1].lower()}{name[1:]}" if joined else f"{power} {name}"
    return f"{name} {words['squared' if term.power == 2 else 'cubed']}"


def _times_x(
    text: str,
    match: re.Match[str],
    times: str,
    said: re.Pattern[str] | None = None,
    decimal: str = ".",
    compared: re.Pattern[str] | None = None,
    *,
    english: bool = False,
    editions: bool = False,
) -> bool:
    """True if the letter x stands for "times": between numbers, or glued after one."""
    after = match.end("x")
    rest = text[after : after + 2]
    # a decimal digit, not a superscript: "1x⁶" is "1 x⁶", not "1 times ⁶"
    if match["space"]:
        # where the decimal sign is a comma, ".45" is a number the numbers step reads in
        # the same run ("0 Komma 4 5"): "2019 x .45" reads "mal" then too (#253)
        point = decimal == "," and _POINT_NUMBER.match(text, after) is not None
        return rest[:1].isdecimal() or (rest[:1] == " " and rest[1:2].isdecimal()) or point
    if match["number"] == "0" and rest[:1] in _HEX and rest[:1] != "":
        return False  # "0x1F"
    if rest[:1].isdecimal():
        return True
    if len(rest) == 2 and rest[0] in "⁺⁻" and rest[1] in "⁰¹²³⁴⁵⁶⁷⁸⁹":
        return False  # "3x⁻²" is "3 x⁻²", as "1x⁶" is
    if rest[:1] == "[":
        # a glued bracket makes "x[2]" an indexed name, as "f[2]" is; read "times", it would
        # stand after a word on a second run and go as a citation ("3 times [2]", #1360)
        return False
    return _boundary(text, after) and not _in_algebra(
        text,
        match.start("number"),
        after,
        times,
        said,
        compared,
        english=english,
        editions=editions,
    )


def _said_around(text: str, start: int, end: int, said: re.Pattern[str]) -> bool:
    """True if a comparison sign as the statistics step reads it stands right before the
    number or right after the x ("gleich 2x", "2x kleiner als 3"): a second run then sees
    "2x" just as the first saw it in "=2x"."""
    before, after = _said_patterns(said.pattern)
    return bool(before.search(text, max(0, start - 32), start) or after.match(text, end))


@cache
def _said_patterns(words: str) -> tuple[re.Pattern[str], re.Pattern[str]]:
    return re.compile(rf"(?<!\w)(?:{words}) *\Z"), re.compile(rf" *(?:{words})(?!\w)")


# "2x\u00b3" as the numbers step reads it, "2x cubed" (#3060)
_POWER_SAID = re.compile(r" (?:squared|cubed|to the power of|Quadrat|hoch)(?!\w)")
# what a function is of: "sin 2x", "cos\u00b2 2x", "f(2x)" (#3090)
_FUNCTION_BEFORE = re.compile(
    r"(?<![^\W\d_])(?:(?:sin|cos|tan|cot|ln|exp|sinh|cosh|tanh)"
    r"(?:\u00b2|\u00b3|\^[23]| squared| cubed| Quadrat| hoch 3)? ?\(?|(?:log|[^\W\d_])\()\Z"
)
# "1/(2x)", also as the slash is read (#3102)
_SLASH_BEFORE = re.compile(r"(?:[\w)]/|\b(?:over|durch) )\(\Z")


def _in_algebra(
    text: str,
    start: int,
    end: int,
    times: str,
    said: re.Pattern[str] | None = None,
    compared: re.Pattern[str] | None = None,
    *,
    english: bool = False,
    editions: bool = False,
) -> bool:
    """True for "2x" in a formula: an operator right before the number or after the x
    ("y = 2x + 1", "3x^2", "= 4x."), so the x is the variable, not "times". The word this
    step reads for "×" counts as that operator, on either side, so "×5x" and its reading
    "times 5x" agree, and "5x×" and "5x times" (#253)."""
    if _FUNCTION_BEFORE.search(text, max(0, start - 16), start):
        return True
    if text[end : end + 1] == ")" and _SLASH_BEFORE.search(text, max(0, start - 8), start):
        return True
    # a number that ends a power the numbers step read in words ("= 10 to the power of 3x")
    # is judged by what stands before the power's base too, as it was before the power was
    # read ("= 10³x", #2073)
    base = _power_base("en" if english else "de")
    found = base.search(text, max(0, start - 64), start) if base else None
    if found is not None and _in_algebra(
        text, found.start(), end, times, said, compared, english=english, editions=editions
    ):
        return True
    if _POWER_SAID.match(text, end):
        return True
    head = text[max(0, start - len(times) - 3) : start].rstrip(" ")
    if head.endswith(times) and not head[: -len(times)][-1:].isalnum():
        return True
    # a citation the citations step removes after "Nx" is gone on a second run: "3x (Smith,
    # 2019) > 2x" is "3x > 2x" then, so what follows the citation decides, here and below
    # (#1233)
    past = _past_citation(text, end, "en" if english else "de", editions)
    tail = text[past : past + len(times) + 3].lstrip(" ")
    if tail.startswith(times) and not tail[len(times) : len(times) + 1].isalnum():
        return True
    if said is not None and _said_around(text, start, past, said):
        return True
    if compared is not None and compared.search(text, max(0, start - 24), start):
        return True  # "y less than 2x" (#358, D-646)
    if english and _minus_said_before(text, start):
        return True  # "minus 3x", the reading of a minus sign before "3x" (#997)
    if english and (
        _minus_said_after_en().match(text, past) or _compared_after_en().match(text, past)
    ):
        return True  # "3x minus 2", "3x greater than y": the readings of signs after "3x"
    if _MINUS_AFTER.match(text, past) or _MINUS_BEFORE.search(text, max(0, start - 12), start):
        return True  # "2x - 3 = 0" is "2x minus 3 gleich 0" to a second run (#3105)
    before = head[-1:]
    before_at = max(0, start - len(times) - 3) + len(head) - 1
    ahead = text[past : past + 3]
    after = ahead.lstrip(" ")[:1]
    after_at = past + len(ahead) - len(ahead.lstrip(" "))
    # the "=" or ">" of an arrow of logic is no operator: the statistics step reads "=>" as
    # "implies", and "3x" before that word is "3 times" on a second run, as "3x ⇒" is (#843)
    # ... nor, in English, a "<" or ">" right after such an arrow: its reading follows the
    # arrow's words ("is implied by greater than 3x"), where a bare "greater than" is prose
    # and a second run reads "3 times" (D-605, #984)
    # ... nor, in English, any bare "<" or ">" the statistics step reads as words, unless its
    # words are the sign on a second run: "y > 3x", "(a) > 3x", but not "A > 3x" (#988, D-646)
    # ... nor a minus sign that is a piece of an arrow printed in pieces, a left arrow and
    # minus signs before "3x" or minus signs and a right arrow after it: the numbers step
    # reads the pieces as one arrow, which a second run sees next to "3x" (#970)
    if (
        before != ""
        and before in _OPERATORS
        and not _arrow_before(text, start)
        and not LEFT_ARROW_TAIL.search(text, max(0, before_at - 16), before_at + 1)
        and not (english and before in "<>" and _arrow_before(text, before_at))
        and not (english and _bare_comparison(text, before, before_at, compared, editions))
    ):
        return True
    # ... and, in English, a bare "<" or ">" after "Nx" counts only where its words do on a
    # second run (`_COMPARED_AFTER_EN`): "3x > 2" is "3 times greater than 2", as "2 < 3x" is.
    # In English a figure dash (U+2012) after it counts as a minus sign does: the numbers step
    # reads it before a number after "times" as "minus" (#1032); before "Nx" it is a range
    # dash ("2 to 3x"), and German reads it as printed
    return (
        after != ""
        and after in _OPERATORS + ("(\u2012" if english else "(")
        and not _arrow_of_logic(_LOGIC_ARROW.match(text, after_at), text)
        and not _PIECED_RIGHT_ARROW.match(text, after_at)
        and not (english and _bare_comparison_after(text, after, after_at, editions))
    )


def _bare_comparison_after(text: str, sign: str, at: int, editions: bool = False) -> bool:
    """True if the `sign` at `at`, after "Nx", is a "<" or ">" the statistics step reads alone
    as "less than" or "greater than", and those words before what follows are prose on a
    second run (`_COMPARED_AFTER_EN`)."""
    if sign not in ("<", ">") or not _read_alone(text, at):
        return False
    # ... past a citation the citations step removes after the sign: "3x > (Smith, 2019) 2x"
    # is "3x > 2x" on a second run (#1233)
    past = _past_citation(text, at + 1, "en", editions)
    said_after = " less than " + text[past : past + 32].lstrip()
    return _compared_after_en().match(said_after) is None


def _past_citation(text: str, at: int, language: str, editions: bool = False) -> int:
    """Where the round or square citations that the citations step removes right at `at`
    end (white space before each included, one after another: "(Smith, 2019) (Jones,
    2020)"), or `at` if none starts there."""
    removals: tuple[tuple[int, int], ...] | None = None
    while True:
        bracket = at + len(text[at : at + 3]) - len(text[at : at + 3].lstrip(" "))
        if text[bracket : bracket + 1] not in ("(", "["):
            return at
        if removals is None:
            removals = unread_in(Unread.CITATION_GUESS, text, language, editions=editions)
        found = next((end for start, end in removals if at <= start <= bracket < end), None)
        if found is None:
            return at
        at = found


def _read_alone(text: str, at: int) -> bool:
    """True if the English statistics step reads the sign at `at` on its own: its reading
    holds nothing printed but the sign and the white space around it (#1010)."""
    found = holding(readings_of("statistics", text, "en"), at)
    return found is not None and text[found.start : found.end].strip() == text[at]


def _minus_said_before(text: str, start: int) -> bool:
    """True if "minus" stands right before the number at `start` as the reading of a minus
    sign, not as the end of "plus or minus" ("±")."""
    minus = _minus_said_en().search(text, max(0, start - 24), start)
    return minus is not None and not _plus_or_before_en().search(
        text, max(0, minus.start() - 24), minus.start()
    )


def _bare_comparison(
    text: str, sign: str, at: int, compared: re.Pattern[str] | None, editions: bool = False
) -> bool:
    """True if the `sign` at `at` is a "<" or ">" the statistics step reads alone as "less
    than" or "greater than", and those words after what stands before it are prose on a second
    run (`_COMPARED_EN`): then the sign makes no variable of the "Nx" after it either."""
    if sign not in ("<", ">") or compared is None:
        return False
    joined = at > 0 and text[at - 1] in ARROW_JOINS
    if joined and not LEFT_ARROW_TAIL.search(text, max(0, at - 16), at):
        return False  # "A << 3x", "A -> 3x": left as printed, a sign on both runs
    before = text[:at].rstrip(" ")
    if before.endswith(")"):
        # a citation the citations step removes there is gone on a second run: "x (Smith,
        # 2019) > 3x" reads "x greater than 3 times" then, no bracket compared (#1032)
        for start, end in unread_in(Unread.CITATION_GUESS, text, "en", editions=editions):
            if start < len(before) <= end:
                before = text[:start].rstrip(" ")
                break
    said_before = before[-32:] + " less than "
    return compared.search(said_before) is None


def _arrow_before(text: str, at: int) -> bool:
    """True if an arrow of logic ends right before `at`, maybe with spaces between: one the
    statistics step reads whole there, not the start of a longer run ("=>" in "=>>")."""
    found = _LOGIC_ARROW_BEFORE.search(text, max(0, at - 16), at)
    if found is None:
        return False
    whole = _LOGIC_ARROW.match(text, found.start())
    if whole is None or whole.end() != found.start() + len(found.group().rstrip(" ")):
        return False
    return _arrow_of_logic(found, text)


def _arrow_of_logic(found: re.Match[str] | None, text: str) -> bool:
    """True if `found` is an arrow the statistics step reads as one: not the end of a longer
    ASCII run ("==>", ">=>"), whose signs stay operators as there (#843)."""
    return found is not None and not in_ascii_run(text, found.start(), found.group().rstrip(" "))
