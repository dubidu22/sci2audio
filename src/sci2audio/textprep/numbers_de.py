# ruff: noqa: RUF001, RUF002, RUF003
# (minus signs, dashes and superscripts are what these rules are about)
"""German numbers the voice reads wrong (TP-09, TP-13, #130): the numbers step's German rules.

The German voice's front end (espeak-ng German, through misaki) reads plain whole numbers
well, "2019" and "10 000" too, but loses the decimal comma ("2,5" is "zwei fünf"), reads the
years 1100 to 1999 as counts, says nothing for ranges, ordinals, fractions, ratios and powers,
and breaks "1.234" (plans/v11-german-measure-misaki.txt). `find_numbers_de` proposes a
`replace` edit only for those; digits stay digits wherever the voice reads them, and each
reason quotes the printed text (in English, as every reason in the report).

- N-de-1 (D-478): decimals "2,45" read "2 Komma 4 5", the digits after the comma one by one;
  a point decimal after a comparison sign, or with a leading point ("r = .45"), the same; a
  point after a label word ("Abschnitt 2.5") reads "Punkt". Any other point is left as printed.
- N-de-2: thousands points "1.234" read "1234".
- N-de-3 (D-479): 1100 to 1999 read as a year, "19 hundert 98", after a year word; "1990er";
  and with no year word before a lowercase word or a phrase end, after a lowercase word but a
  sign's, a listed capitalised word or at a sentence start ("Die Studie erschien 1987.",
  `_bare_year`, #1688), while a label, sign, colon, bracket or number before it leaves it as
  printed. Before a capitalised word, 1500 to 1999 may as well be a count: the step reports
  that as a doubt (`_year_or_count`, #1676). What stands around the number is read past a
  citation or link removed next to it, as a second run reads it (#1744). Before "pro" or "je"
  it is a rate's count, never a year (#1879).
- N-de-4: ranges read "bis".
- N-de-5, N-de-6: ordinals and dates with the ending the word before asks for ("am 3. Mai" is
  "am dritten Mai", "12.03.2019" "zwölfter März 2019", "2019-03-12" the same).
- N-de-7: fractions "1/2" "ein halb", "2/3" "2 Drittel", "17/20" "17 von 20".
- N-de-8: ratios "3:1" "3 zu 1"; times "13:30 Uhr" "13 Uhr 30".
- N-de-9: powers "10⁶" "10 hoch 6", "x²" "x Quadrat"; a caret power the units step leaves
  after a unit, "2 m^(5)" "2 Meter hoch 5" (#1364).
- N-de-10: Roman numerals after a keyword ("Kapitel IV" is "Kapitel 4").

The statistics step reads the comparison signs (statistics_de.py); units, %, ×, ≈ and µ are
the units step's (#113). One reading of the units step's is proposed here, for English too
(`tildes_read_after`, used by numbers.py): a "~" after a number this step reads in words, which
the units step leaves after the printed digits and reads after the words ("1/2 ~ 2" is "ein
halb etwa 2", #1234). The dashes of a run of Roman numerals are decided here for both languages
too (`dash_run_read`, #1231), so one rule holds for every dash in each. One reading of the
statistics step's is proposed here as well: an arrow of logic after a date without its year
read in words, which the statistics step leaves after the date's full stop and reads after the
month ("am 3.4. ⇒ Mai" is "am dritten April daraus folgt Mai", #1383).

Every rule decides the same on the printed text and on the script a run made of it, so a second
run changes nothing. Where a reading would give another rule or step something new to read, the
number is left as printed: before a unit or an "x" the units step leaves alone
(`_unit_left_alone`, `_x_left_alone`), before a dash, colon or slash that joins it to another
number, and in a label's run that is left as printed. A full stop that ends a word counts as a
space (`STOP_DE`), since the abbreviations step reads "Abb.1:1" as "Abbildung 1:1".
"""

from __future__ import annotations

import calendar
import re
import unicodedata
from collections.abc import Callable, Container, Iterator, Mapping, Sequence
from dataclasses import replace
from functools import cache
from itertools import pairwise

from sci2audio.textprep.amounts_de import amounts_de
from sci2audio.textprep.charges import signs_read
from sci2audio.textprep.chemistry import formula_amounts, reactions
from sci2audio.textprep.clock_lists import clock_lists
from sci2audio.textprep.daily_life import amounts_of_a_day
from sci2audio.textprep.day_pairs import months_of_a_year
from sci2audio.textprep.fraction_units import (
    fractions_in_compounds,
    fractions_with_units,
    time_signatures,
)
from sci2audio.textprep.inline_maths import numbered_maths
from sci2audio.textprep.lab_amounts import emission_at, lab_amounts
from sci2audio.textprep.list_dots import list_dots
from sci2audio.textprep.lives import LIFE_SIGNS
from sci2audio.textprep.measure_ranges import measure_ranges
from sci2audio.textprep.measures import (
    per_body_surface,
    primes_read,
    rates_by_area,
    running_times,
    scales_of_ten,
)
from sci2audio.textprep.money import amounts_before_de
from sci2audio.textprep.notation import (
    AFTER_A_POWER,
    AFTER_A_POWER_OF_TEN,
    DOUBLE_ARROW,
    FILE_NUMBER_DE,
    GLUED_LETTER,
    GLUED_MINUS,
    PERCENT_POINTS,
    ROMAN,
    ROMAN_PART,
    RUN_SEP,
    SQUARED_STATISTICS,
    STOP_DE,
    SUPER,
    SUPER_DIGIT,
    SUPERSCRIPTS,
    UNIT_LETTERS_BEFORE,
    UNSAID_UNIT_POWER,
    WINDOW,
    Candidate,
    arrows,
    as_one_arrow,
    bracket_powers,
    bracket_ranges,
    dash_minuses,
    e_numbers,
    exponent_words,
    fold,
    fraction_powers,
    glued_to_a_word,
    in_a_glued_run,
    is_duration,
    iso_dates,
    mixed_numbers,
    part_numbers,
    phone_numbers,
    pick,
    range_reason,
    roman_candidates,
    roman_value,
    short_year_range,
    slash_labels,
    standard_year,
    text_before,
    unit_follows,
    unit_starts_at,
    verse_candidates,
)
from sci2audio.textprep.numeral_nouns import named_by_custom, numbered_names, numbers_things
from sci2audio.textprep.paired_amounts import paired_amounts
from sci2audio.textprep.plain_maths import typed_powers
from sci2audio.textprep.prices_de import prices_de
from sci2audio.textprep.quantities_de import francs_before
from sci2audio.textprep.raised_powers import closed_powers, exponent_printed, function_classes
from sci2audio.textprep.readings import (
    Reading,
    Removed,
    ending_at,
    first_from,
    holding,
    last_before,
    read_in_full_to,
    readings_of,
    words_of,
)
from sci2audio.textprep.rulers import rulers_de
from sci2audio.textprep.slash_pairs import decimal_scores, nine_eleven_de, pair_unit_de
from sci2audio.textprep.statutes import paragraphs_of_a_statute, parts_of_a_sentence
from sci2audio.textprep.tongues import bearings_de
from sci2audio.textprep.wording import wording_for
from sci2audio.textprep.wordlists import abbreviations, opens_sentence, units

# --- number words ----------------------------------------------------------------------------
_ONES = ("", "ein", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun")
_TEENS = (
    "zehn",
    "elf",
    "zwölf",
    "dreizehn",
    "vierzehn",
    "fünfzehn",
    "sechzehn",
    "siebzehn",
    "achtzehn",
    "neunzehn",
)
_TENS = ("", "", "zwanzig", "dreißig", "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig")
_TENS += ("neunzig",)
# the ordinal stems that are not the number word and "st"
_ORDINAL_STEMS = {1: "erst", 3: "dritt", 7: "siebt", 8: "acht"}
MAX_ORDINAL = 999_999

MONTHS = (
    "Januar",
    "Februar",
    "März",
    "April",
    "Mai",
    "Juni",
    "Juli",
    "August",
    "September",
    "Oktober",
    "November",
    "Dezember",
)
_MONTH_FORMS = frozenset(
    {*MONTHS, "Jänner", "Jan", "Feb", "Febr", "Mär", "Mrz", "Apr", "Jun", "Jul", "Aug", "Sep"}
    | {"Sept", "Okt", "Nov", "Dez"}
)


def _below_hundred(n: int) -> str:
    if n < 10:
        return _ONES[n]
    if n < 20:
        return _TEENS[n - 10]
    tens, ones = divmod(n, 10)
    return f"{_ONES[ones]}und{_TENS[tens]}" if ones else _TENS[tens]


def _below_thousand(n: int) -> str:
    hundreds, rest = divmod(n, 100)
    head = f"{_ONES[hundreds] if hundreds > 1 else ''}hundert" if hundreds else ""
    return head + _below_hundred(rest)


def _cardinal(n: int) -> str:
    """The number word of 0 < n < 1 000 000 as it starts a compound ("ein", not "eins")."""
    thousands, rest = divmod(n, 1000)
    head = f"{_below_thousand(thousands) if thousands > 1 else ''}tausend" if thousands else ""
    return head + _below_thousand(rest)


def ordinal(n: int, ending: str) -> str:
    """The ordinal word of 1 to 999 999 with its ending: ordinal(3, "en") is "dritten"."""
    if not 0 < n <= MAX_ORDINAL:
        raise ValueError(f"no German ordinal for {n}")
    last = n % 100
    head = _cardinal(n - last) if n - last else ""
    if last == 0:
        stem = head + "st"
    elif last < 20:
        stem = head + _ORDINAL_STEMS.get(last, (_ONES + _TEENS)[last] + "t")
    else:
        stem = head + _below_hundred(last) + "st"
    return stem + ending


def year_words(year: int) -> str:
    """A year as German says it: 1100 to 1999 in hundreds ("19 hundert 98"), else digits."""
    if 1100 <= year <= 1999:
        hundreds, rest = divmod(year, 100)
        return f"{hundreds} hundert {rest}" if rest else f"{hundreds} hundert"
    return str(year)


# --- context words ---------------------------------------------------------------------------
_PREVIOUS_WORD = re.compile(r"(?P<word>[^\W\d_]+)(?P<dot>\.)?\s+\Z")
_NEXT_WORD = re.compile(r"\s+(?P<word>[^\W\d_]+)(?P<dot>\.)?")
# words before a number that make it a year whatever follows (D-479)
YEAR_WORDS = frozenset(
    {"jahr", "jahre", "jahres", "jahren", "jahrs", "frühjahr", "frühling", "sommer", "herbst"}
    | {"winter", "wintersemester", "sommersemester", "ws", "ss", "wise", "sose"}
    | {month.lower() for month in _MONTH_FORMS}
)
# words before a number that make it a year unless a noun follows ("seit 1998 gibt es", but
# "um 1500 Teilnehmer")
_MAYBE_YEAR_WORDS = frozenset(
    {"seit", "bis", "ab", "um", "von", "zwischen", "zw", "im", "anfang", "mitte", "ende"}
)
# nouns before a number that make it a year as the words above do, printed with a capital
# ("Ausgabe 1998", but "er stand 1998"; "Stand 1500 Punkte" is a count, #591). Not in
# YEAR_WORDS, which the citations step reads too. "Version" is none: "Version 1909" and
# "(Version 1234)" are software's version numbers
_EDITION_WORDS = frozenset({"ausgabe", "stand", "fassung", "jahrgang", "jg"})
# ... and "Auflage" only when the number ends the phrase ("(Auflage 1985)"): "Die Auflage
# 1500 wurde verkauft" is a print run (#591)
_PRINT_RUN = frozenset({"auflage", "aufl"})
# ... and with a colon after it ("Stand: 1998", #782)
_COLON_WORD = re.compile(r"(?P<word>[^\W\d_]+):\s+\Z")
_PHRASE_END = re.compile(r"\s*(?:[)\],;:!?]|\.(?!\d)|\Z)")
# "zwischen 1990 und 1995": a number joined on to a year is a year too
_DIGIT_BEFORE = re.compile(r"\d\s*\Z")
# ... or a round year a first run read in hundreds ("1500" is "15 hundert")
_NUMBER_OR_HUNDREDS_BEFORE = re.compile(r"\d(?: hundert)?\s*\Z")
# a "bis" a range made: after a number, or after "Uhr" ("13 Uhr–1234")
# a power's exponent counts too: "10⁶–1234" reads "10⁶ bis 1234" (#253)
# and a year read in hundreds: "1500-1998" reads "15 hundert bis 1998" (#253)
_RANGE_BEFORE = re.compile(r"(?:\d[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]{0,2}|\bUhr|\d hundert)\s*\Z")
_JOINED_YEAR = re.compile(r"(?:\s*[\u2013\u2012\u2014-]\s*|\s+(?:und|u\.|oder|bis|bzw\.)\s+)\Z")
_JOINED_NEXT = re.compile(
    r"(?:\s*[\u2013\u2012\u2014-]\s*|\s+(?:und|u\.|oder|bis|bzw\.)\s+)"
    # a full stop or a comma after the run ends it ("Auflage 1998 und 1999.", #806), as ")"
    # does; a decimal ("1999,5") does not
    r"(?:1[1-9]\d\d|\d{1,2}\.\d{3})(?!\d|[.,]\d)"
)


def _is_year(
    text: str,
    start: int,
    end: int,
    years: list[tuple[int, int]],
    worded: Container[int] = (),
    removed: Removed | None = None,
) -> bool:
    """True if the number at start:end is read as a year (N-de-3). `worded` are the ends of
    the caret powers whose exponent is read into a word (`_power_read_as_word`). What follows
    a number is judged past the citations and links removed right after it, as a second run
    sees it there (`Removed`, #1744): "seit 1998 [12] Probanden" is "seit 1998 Probanden"."""
    removed = removed or Removed(text, "de")
    before = text_before(text, start)
    joined = [end_ for _, end_ in years if end_ <= start]
    if joined and _joined_year(text, joined[-1], start, removed):
        return True
    # "Stand: 1998" as "Stand 1998" (#782), but "Anzahl: 1998" and "seit: 1998" stay counts
    colon = _COLON_WORD.search(before)
    previous = colon or _PREVIOUS_WORD.search(before)
    if previous is None:
        return False
    word = previous["word"].lower()
    edition = previous["word"][0].isupper() and word in _EDITION_WORDS | _PRINT_RUN
    if colon is not None and not edition:
        return False
    if word in YEAR_WORDS:
        return True
    if not (edition or word in _MAYBE_YEAR_WORDS) or (
        colon is None
        and previous["dot"]
        and word not in ("jg", "zw", "aufl")  # read "Jahrgang 1980", "zwischen 1990"
    ):
        return False
    range_before = _RANGE_BEFORE.search(before, 0, previous.start()) if word == "bis" else None
    if range_before is not None:
        # "x^2 bis 1234" is "x Quadrat bis 1234" after the first run: no number before "bis",
        # so the year is read, as after "x²" (#1082)
        number_end = start - len(before) + range_before.start() + len(range_before[0].rstrip())
        if not _power_read_as_word(text, number_end, worded):
            return False  # "1 bis 1234": a range ("1–1234" on the first run), not "bis 1998"
    # "zwischen 1234 und 1567 Probanden": the word after the last number of a joined run
    # decides for the whole run, as on a second run, where "1234 und" has no year before it
    seen, end = _run_end(text, end, removed)
    if word in _PRINT_RUN:
        return _PHRASE_END.match(seen, end) is not None
    if _unit_follows(seen, end) or _UNREAD_UNIT.match(seen, end):
        return False  # "seit 1998 %": the units step's ("1998 Prozent", a capital after it)
    following = _NEXT_WORD.match(seen, end)
    if following is not None and following["word"] in words_of("units", "de").per:
        return False  # "seit 1125 m^{-3}" is "seit 1125 pro Kubikmeter" to a second run (#1879)
    # "seit 1998x" is "seit 1998 mal" after the units step, which a second run reads alike
    times = words_of("units", "de").signs["\u00d7"]
    return following is None or not (following["word"][0].isupper() or following["word"] == times)


# the years a count is as likely as: English's range, up to the last year read in hundreds;
# below it ("1234 Probanden") a count is far likelier, and from 2000 both read alike (#1676)
_YEAR_OR_COUNT = range(1500, 2000)
# a number, or a year a first run read in hundreds, joined on before this one
_NUMBER_JOINED_ON = re.compile(
    r"(?:\d hundert|(?P<digit>\d))"
    r"(?:\s*[\u2013\u2012\u2014-]\s*|\s+(?:und|u\.|oder|bis|bzw\.)\s+)\Z"
)


def _number_joined_on(text: str, before: str, offset: int, worded: Container[int]) -> bool:
    """True if a number is joined on at the end of `before`, which starts at `offset` in
    `text` (`_NUMBER_JOINED_ON`), but for a caret power's exponent a first run reads into a
    word (`worded`, #1923): "5 m^2 und" is "5 Quadratmeter und" then."""
    joined_on = _NUMBER_JOINED_ON.search(before)
    return joined_on is not None and not (
        joined_on["digit"] is not None
        and _power_read_as_word(text, offset + joined_on.end("digit"), worded)
    )


def _year_or_count(
    text: str,
    start: int,
    end: int,
    removed: Removed | None = None,
    worded: Container[int] = (),
) -> bool:
    """True if the number at start:end may be a year or a count of what follows it, and
    only the word before it decides (#1676): a number of `_YEAR_OR_COUNT` before a
    capitalised word that is no unit, printed or as the units step reads it ("1987 kWh" is
    "1987 Kilowattstunden" to a second run). One joined to another number, after an edition
    word or after a power's "hoch" (an exponent, "x hoch 1600 Proben", #1897) is the rule's
    alone; a caret power's exponent a first run reads into a word (`worded`) joins nothing,
    as a second run sees no number there ("5 m^2 und 1600 Proben", #1970). Both are judged
    past the citations and links removed after a number, as `_is_year` judges them
    (#1744)."""
    if int(text[start:end]) not in _YEAR_OR_COUNT:
        return False
    removed = removed or Removed(text, "de")
    seen = removed.seen_after(end)
    following = _NEXT_WORD.match(seen, end)
    if following is None or not following["word"][0].isupper() or _unit_follows(seen, end):
        return False
    if following["word"] in words_of("units", "de").measures:
        return False
    before = text_before(text, start)
    if _number_joined_on(text, before, start - len(before), worded) or _joined_past_removal(
        text, start, removed, worded
    ):
        return False
    previous = _COLON_WORD.search(before) or _PREVIOUS_WORD.search(before)
    if previous is None:
        return True
    word = previous["word"]
    if previous[0].rstrip() == _power_word():
        return False  # no full stop or colon after it: "x hoch 1600 Proben" is a power
    return not (word[0].isupper() and word.lower() in _EDITION_WORDS | _PRINT_RUN)


# capitalised words after which a number may be a year as after a lowercase word (#1688): an
# article, "In" and the time words; any other capital makes it a label ("Seite 1234")
_BARE_YEAR_CAPITALS = frozenset(
    {"der", "die", "das", "den", "dem", "des", "in", "erst", "bereits", "schon", "noch"}
    | {"auch", "damals", "spätestens", "frühestens", "nach", "vor", "gegen"}
    | {"geboren", "gestorben"}  # (#2958)
)
# the articles after which the abbreviations step reads "Geb." "Gebäude" (#2950)
_BUILDING_BEFORE = re.compile(
    r"\b(?:das|im|vom|dem|ins|zum|beim|ein|einem|des|eines)\s\Z", re.IGNORECASE
)
# lowercase words that mark an approximate count, printed or as the abbreviations step reads
# "ca."
_APPROXIMATE = frozenset({"etwa", "ungefähr", "ca", "zirka", "circa"})
_SENTENCE_END = re.compile(r"[.!?]\s+\Z")
# the unit symbols de/units.toml leaves out on purpose, "t" (Tonne), "a" (Jahr) and "kB": the
# units step reads them on neither run, so a number before one is a count on both, as before a
# unit it reads ("1234 kg"); judged by what follows, it would be a year where a first run sees
# a number joined on before it ("m^2 und 1234 t") and a second run a word ("Quadratmeter und
# 1234 t", #1892)
_UNREAD_UNIT = re.compile(r"\s{1,2}(?:t|a|kB)(?![^\W\d_])")
# a thousands number joined on after it: "1234-12.345"
_JOINED_THOUSANDS = re.compile(r"(\d{1,2})\.(\d{3})\Z")
# "1234 bis 1" is the range "1234–1" a first run read
_RANGE_READ_AFTER = re.compile(r"\s+bis(?=\s+[−-]?[.,]?\d)")
# the number a dash range leads to, signed or not; a hyphen-minus that ends a line before a
# digit signs it too, as the hyphens step joins that line and a second run sees "–-1" (#2193)
_RANGE_NUMBER_AHEAD = r"(?=[\u2212-]?[.,]?\d|-\n\d)"
# ... and a dash the ranges rule reads "bis" (`_DASH_RANGE`)
_RANGE_DASH_AFTER = re.compile(r"(?:\s*[\u2013\u2012]\s*|\u2014)" + _RANGE_NUMBER_AHEAD)
# ... and a count's range to one of a unit, "1234 – 1 N", whose "1" is said "ein" (#2278)
_RANGE_TO_ONE = re.compile(
    r"(?:\s*[\u2013\u2012]\s*|\u2014|\s+bis\s+)(?:(?P<one>1)(?=\s)|ein(?:e[mnr]?)?\s+(?P<word>\w+))"
)


@cache
def _sign_words(last: bool) -> frozenset[str]:
    """The lowercase words next to which a number stays as printed (#1688): the word the
    statistics and units steps say a sign or an arrow with, its last before the number
    ("n = 1523" is "n gleich 1523"), its first after it ("1987 ⇒ x" is "1987 daraus folgt
    x"), so both runs read alike; before it also the words of an approximate count, the
    word a step writes before a number it reads ("t(1234, 1)" is "t mit 1234 und 1 …") and
    the word this step writes before a power's exponent ("x¹¹¹²" is "x hoch 1112", #1897)."""
    statistics = words_of("statistics", "de")
    said = [
        *statistics.signs.values(),
        *statistics.arrows.values(),
        *words_of("units", "de").signs.values(),
    ]
    words = frozenset(reading.split()[-1 if last else 0].lower() for reading in said)
    if not last:
        return words
    return words | _APPROXIMATE | statistics.before_number | {_power_word()}


@cache
def _power_word() -> str:
    """The word this step writes right before a power's exponent, from its own table."""
    return words_of("numbers", "de").signs["^"].split()[-1]


@cache
def _power_after() -> re.Pattern[str]:
    """The power word and a number after a power's base, a sign or its word between them
    ("1234 hoch minus 4", "1234 hoch 2"): the shape a first run writes for "1234⁻⁴", so a
    number before it is a base, while the adjective ("Die Quote war 1987 hoch.") has none
    (#2004)."""
    minus = re.escape(words_of("numbers", "de").signs["\u2212"])
    return re.compile(rf"\s+{re.escape(_power_word())}\s+(?:(?:{minus}|plus)\s+|[\u2212+-])?\d")


def _bare_year(
    text: str,
    start: int,
    end: int,
    removed: Removed,
    after: _AfterNumber | None = None,
    worded: Container[int] = (),
) -> bool:
    """True if the number at start:end, which no year word makes a year, is read as one
    (#1688, widening D-479): before a phrase end or a lowercase word that is no unit and no
    "pro" or "je" (#1879), and after a lowercase word but a sign's or an approximate count's,
    a listed capitalised word (`_BARE_YEAR_CAPITALS`) or at a sentence's start. A label
    ("Seite 1234"), a sign, colon, bracket, comma or number before it leaves it as printed,
    but for a caret power's exponent a first run reads into a word (`worded`, #1923): "5 m^2
    und 1234" is "5 Quadratmeter und 1234" then, with no number before "und".
    Both sides are judged as a second run sees them, past the citations and links removed
    there, and the word after it as this step reads a date, an ordinal or a fraction there
    (`_word_ahead`, with `after` made for `text`): "1234 12.03.2019" is "1234 zwölfter März
    2019" then."""
    joined = _JOINED_NEXT.match(removed.seen_after(end), end)
    thousands = _JOINED_THOUSANDS.search(joined[0]) if joined is not None else None
    if thousands is not None and not 1100 <= int(thousands[1] + thousands[2]) <= 1999:
        return False  # "1234-12.345" is a range of counts, "1234 bis 12345" on a second run
    seen, end = _run_end(text, end, removed)
    if _unit_follows(seen, end) or _UNREAD_UNIT.match(seen, end):
        return False
    to_one = _RANGE_TO_ONE.match(seen, end)
    if to_one is not None and (
        _unit_follows(seen, to_one.end("one"))
        if to_one["one"]
        else to_one["word"] in words_of("units", "de").measures
    ):
        return False
    if _power_after().match(seen, end):
        return False  # a power's base: "1234⁻⁴" is "1234 hoch minus 4" to a second run (#2004)
    reader = after if after is not None and seen is text else _AfterNumber(seen)
    range_after = _RANGE_READ_AFTER.match(seen, end) or _RANGE_DASH_AFTER.match(seen, end)
    # ... unless the number after "bis" is read into a word: "1234 bis 12.03.2019" and
    # "1234–1/2" are "1234 bis zwölften März 2019" and "1234 bis ein halb" on a second run,
    # a lowercase word after it
    if range_after is not None and _word_ahead(seen, range_after.end(), reader, glued=True) is None:
        return False
    following = _NEXT_WORD.match(seen, end)
    if range_after is not None:
        word_after: str | None = "bis"
    elif following is not None:
        word_after = following["word"]
    else:
        word_after = _word_ahead(seen, end, reader)
    if word_after is None:
        if _PHRASE_END.match(seen, end) is None:
            return False
    elif not word_after[0].islower() or word_after in _sign_words(last=False) or word_after == "x":
        return False  # "1987 x 5" is "1987 mal 5" after the units step, or a variable
    elif word_after in words_of("units", "de").per:
        return False  # a rate: "1125 m^{-3}" is "1125 pro Kubikmeter" to a second run (#1879)
    if _joined_past_removal(text, start, removed, worded):
        return False
    seen_before, at_start = removed.seen_before(start)
    if read_in_full_to(text, start, "de"):
        seen_before += " "  # "max.1.234" is "maximal 1.234" to a second run, as "max. 1.234"
    before = seen_before[-WINDOW:]
    # the removals cut out only white space after `before`'s last word, so a number in it
    # ends where it ends in `text`
    offset = len(seen_before) - len(before)
    if _number_joined_on(text, before, offset, worded):
        return False
    if before.rstrip()[-1:] in LIFE_SIGNS and _read_before(text, start) is not None:
        return True  # "* 1749" is "geboren 1749" to a second run (#3064)
    previous = _PREVIOUS_WORD.search(before)
    if previous is None:
        return at_start or _SENTENCE_END.search(before) is not None
    word = previous["word"]
    if word.lower() in YEAR_WORDS | _MAYBE_YEAR_WORDS:
        return False  # their own rule (`_is_year`): "1 bis 1234" is a range
    if previous["dot"] and _roman_read_at(seen_before, len(seen_before) - len(before), previous):
        return True  # "Kapitel XIV. 1234" is "Kapitel 14. 1234" then, a number's full stop
    if word == "Geb" and previous["dot"]:  # "Geb. 1856", but "im Geb. 1234" is a building (#2958)
        return _BUILDING_BEFORE.search(before, 0, previous.start()) is None
    if word[0].isupper():
        return word.lower() in _BARE_YEAR_CAPITALS
    # a power's "hoch" has no full stop after it: "Es war hoch. 1987" starts a sentence
    sign = word in _sign_words(last=True) and not (previous["dot"] and word == _power_word())
    # "3 zu 1987" is the ratio "3:1987" a first run read: a word between numbers joins them,
    # one after "15 hundert" too, which a second run sees for "1500"
    number = _NUMBER_OR_HUNDREDS_BEFORE.search(before, 0, previous.start())
    return not sign and (
        number is None
        or _power_read_as_word(text, offset + number.start() + len(number[0].rstrip()), worded)
    )


def _roman_read_at(text: str, offset: int, word: re.Match[str]) -> bool:
    """True if `word`, found in `text` from `offset` on, is a Roman numeral this step reads
    in digits ("Kapitel XIV" is "Kapitel 14")."""
    if not re.fullmatch(ROMAN, word["word"]):
        return False
    end = offset + word.end("word")
    return any(found.end == end for found in _roman_numerals(fold(text)))


def _word_ahead(text: str, end: int, after: _AfterNumber, *, glued: bool = False) -> str | None:
    """The first word a second run sees right after `end` where none is printed (#1688): a
    sign's, a date's or a fraction's this step reads there (`_AfterNumber.word`), or an
    ordinal's ("1234 3. Mai" is "1234 dritter Mai" after the first run); else None. With
    `glued`, a number right at `end` counts too, as after a range's dash ("–1/2")."""
    said = after.word(text, end)
    if said is not None:
        return said
    digit = _DIGIT_AHEAD.match(text, end)
    if digit is None or (digit.end() == end and not glued):
        return None
    said = after.word_read_at(text, digit.end())
    if said is not None:
        return said
    for found in _ordinals(text, after):
        if found.start == digit.end():
            words = found.replacement.split()
            return words[0] if words else None
    return None


def _run_end(text: str, end: int, removed: Removed) -> tuple[str, int]:
    """The text as a second run reads it after the last number of the joined run whose first
    number ends at `end`, and where that number ends in it: past the citations and links
    removed after each number of the run ("1990 [3] und 1995 [4] Probanden" is "1990 und
    1995 Probanden" then)."""
    while True:
        seen = removed.seen_after(end)
        joined_next = _JOINED_NEXT.match(seen, end)
        if joined_next is None:
            return seen, end
        # the run's next number lies past the removal, which shifts the text after it
        end = joined_next.end() - len(seen) + len(text)


def _joined_year(text: str, year_end: int, start: int, removed: Removed) -> bool:
    """True if the number at `start` is joined on to the year that ends at `year_end`, past
    the citations and links removed right after that year ("1990 [3] und 1995")."""
    stop, kept = removed.left(year_end)
    if stop > start:
        return False
    return _JOINED_YEAR.fullmatch(kept + text[stop:start]) is not None


_NUMBER_END = re.compile(r"\d(?!\d)")


def _joined_past_removal(
    text: str, start: int, removed: Removed, worded: Container[int] = ()
) -> bool:
    """True if the number at `start` is joined on to a number before it once the citations
    and links removed right after that number are cut out ("1987 [3] und 1990"); the digits
    in the removed text ("[3]") join nothing, nor does a caret power's exponent in `worded`
    ("5 m^2 [3] und 1234" is "5 Quadratmeter und 1234" to a second run, #1923)."""
    for number in _NUMBER_END.finditer(text, max(0, start - WINDOW), start):
        if _power_read_as_word(text, number.end(), worded):
            continue
        stop, kept = removed.left(number.end())
        if number.end() < stop <= start and _NUMBER_JOINED_ON.fullmatch(
            number[0] + kept + text[stop:start]
        ):
            return True
    return False


# `STOP_DE` (a full stop only where it ends a word) or, for a comma decimal, a thousands
# number, a range, a fraction or a ratio, after a full stop glued to a symbol the units step
# may read as a word: "1 %.452,5" is "ein Prozent.452,5" after it, "1 %.3/4" "ein
# Prozent.3/4". The rules check that it reads a word glued to the stop
# (`_AfterNumber.word_ends_at`, `_symbol_left`): "%.452,5", with no number before the "%",
# stays (#1082, #1083), and so does "A~.3/4", whose "~" is "etwa " with a space, before which
# a second run sees a decimal point (#1235). The symbol is looked for first, so "}." after a
# brace is asked too: "m^{2}." is "Quadratmeter.", a lone "}." stays (#1234)
_STOP_OR_SYMBOL = r"(?:(?<=[^\w\s]\.)(?P<symbol>)|" + STOP_DE + ")"


@cache
def _sign_start() -> str:
    """The first characters of the signs and arrows the statistics step reads as words, as a
    character class. The patterns with it are built at first use: the readings module reaches
    the step's words only once every step module is loaded."""
    said = words_of("statistics", "de")
    return "[" + re.escape("".join(sorted({s[0] for s in (*said.signs, *said.arrows)}))) + "]"


_UNIT_SIGNS = "\u00d7\u2248~\u223c"  # the signs the units step reads: "mal", "ungefähr", "etwa"
_UNIT_SIGN = f"[{_UNIT_SIGNS}]"
_MICRO_SIGN = "\u00b5"  # which the units step reads as the Greek letter, outside a unit
_GREEK_MU = "\u03bc"

# --- N-de-1, N-de-2 decimals and thousands ---------------------------------------------------
# the word a decimal comma or point is read as; the rules that judge a number by what a second
# run sees after it ("1687 Komma 5" is no year, #2127) take it from here, so they cannot drift
_DECIMAL_WORD = "Komma"
# after a caret only as a unit's decimal power, whose words the units step reads before it
# ("m^1,5" is "Meter hoch 1 Komma 5", #2175): checked in code
_COMMA_DECIMAL = re.compile(
    r"(?<![,/])"
    + _STOP_OR_SYMBOL
    + r"(?<![^\WxX])(?P<whole>\d{1,3}(?:\.\d{3})+|\d+),(?P<fraction>\d+)(?![\d_]|[⁺⁻^]|[.,/]\d)"
)


# a point decimal after a comparison sign (a minus may stand between) or a leading point; the
# sign as the statistics step reads it counts too, so a second run decides the same
@cache
def _sign_before() -> re.Pattern[str]:
    signs = words_of("statistics", "de").signs
    return re.compile(
        "(?:["
        + re.escape("".join({key[0] for key in signs} | {"\u0338"}))
        + "]|"
        + "|".join(
            sorted(
                (rf"\b{re.escape(words)}" for words in set(signs.values())),
                key=len,
                reverse=True,
            )
        )
        + r")\s*[\u2212\u2013-]?\Z"
    )


# not before a ratio or fraction: ".5:1" read "0 Komma 5:1" would be a ratio on a second run;
# not after "×" or an x after a number, which the units step may read "mal" ("×.45" and
# "1x.45" are "mal.45", no decimal; "1 x0 Komma 4 5" would be "1 mal 0 ..." next time);
# only a lone "x" is the variable before one: after a word that ends in "x" the point is a
# word's, as after any other letter ("Box.45" stays, "Max.45" is "Maximal 45", #2172)
_POINT_DECIMAL = re.compile(
    r"(?<![.,/:^×])(?<![^\WxX])(?<!\d[xX])(?<!\d [xX])(?<![^\W\d_][xX])"
    r"(?P<whole>\d*)\.(?P<fraction>\d+)"
    # a letter after it is checked in code: a unit the units step reads ("2.5Å") is fine
    r"(?![\d_]|[⁺⁻^]|[.,:/]\d|-\n?\d)"
)
# the same printed with a comma, only right after a comparison sign: "p < ,05", "r = −,45"
# (#2656); a comma anywhere else is no decimal's
# "lag bei ,85 und ,91" (#3094)
_VALUE_BEFORE = re.compile(
    r"(?:(?<!\w)(?:bei|von|auf|unter|\u00fcber|war|betrug|betr\u00e4gt|lag|ist"
    r"|(?<!oder )etwa|rund|nur)"
    r"|(?<!\w),\d{1,3}\s(?:und|bis|oder))\s\Z"
)
_LEADING_COMMA = re.compile(r"(?<![\w.,/:^×]),(?P<fraction>\d+)(?![\d_]|[⁺⁻^]|[.,:/]\d|-\n?\d)")
_X_AFTER = re.compile(r" ?[xX]")
_LINE_END_HYPHEN = re.compile(r"[-\u2010\u2011]\n\Z")
_COUNT_LETTER = r"(?<![\w′'])[Nn]\s*(?:=|{equals})\s*\Z"
# a letter after the number does not stop these: "1.234x" and "1.234Å" are read when the units
# step reads the "x" or the unit, and left as printed when it does not
_THOUSANDS = re.compile(
    # "450 kcal/1.884 kJ", where the slash parts two amounts (#3113)
    r"(?:(?<![,/:^])|(?<=\d\skcal/)|(?<=\d\skJ/)|(?<=\dkcal/)|(?<=\dkJ/))"
    + _STOP_OR_SYMBOL
    + r"(?<![^\WxX])\d{1,3}(?:\.\d{3})+(?![\d_]|[⁺⁻^]|[.,:/]\d)"
)

# words after which a point between numbers is read "Punkt": "Abschnitt 2.5", "Abb. 3.1"
_LABELS = frozenset(
    {"abschnitt", "abschnitte", "abschnitten", "kapitel", "kapiteln", "version", "tabelle"}
    | {"tabellen", "abbildung", "abbildungen", "gleichung", "gleichungen", "formel", "anhang"}
    | {"hypothese", "hypothesen", "studie", "experiment", "teil", "schritt", "unterkapitel"}
    | {"ziffer", "nummer", "punkt", "satz", "regel", "definition", "beispiel", "modell"}
)
_SHORT_LABELS = frozenset({"abb", "tab", "kap", "abschn", "gl", "nr", "anh", "bsp", "def"})
_EXAMPLE_LABELS = frozenset({"beispiel", "bsp"})
_ZUM_BEFORE = re.compile(r"(?<!\w)[Zz]um\s+\Z")
_LABEL_RUN = re.compile(
    # "§ 2.101" is a section too, no thousands number (#3042)
    r"(?:(?<!\w)(?P<label>[^\W\d_]+)(?P<dot>\.)?(?(dot)\s*|\s+)|(?<!§)§\s?(?=\d+\.\d{3}(?!\d)))"
    r"(?P<run>\d+(?:\.\d+)+"
    r"(?:\s*(?:und|oder|bis|[\u2013-])\s*\d+(?:\.\d+)+)*)(?![^\WxX]|[.,]\d)"
)
_POINT = re.compile(r"\.")
_RUN_DASH = re.compile(r"\s*[\u2013-]\s*")  # "Abschnitt 2.5-11.234": "2 Punkt 5 bis 11 ..."
# a number joined after a label's number by a colon, slash or hyphen (an en dash is a range,
# read "bis" in the same run), by a digit or by a power
_JOINED_TAIL = re.compile(r"\s*[:/-]\s*[.,]?\d[\d.,]*")
_LABEL_JOINED_AFTER = re.compile(r"\s*[:/-]\s*[.,]?\d|[.,]?\d|[⁺⁻^⁰¹²³⁴⁵⁶⁷⁸⁹]")


def _decimals(text: str, after: _AfterNumber | None = None) -> list[Candidate]:
    found = []
    after = after or _AfterNumber(text)
    for match in _COMMA_DECIMAL.finditer(text):
        if text[match.start() - 1 : match.start()] == "^" and not _unit_power_before(
            text, match.start()
        ):
            continue  # "x^1,5": the power is the numbers step's, left as printed
        if _x_left_alone(text, match.end()) or _unit_left_alone(text, match.end()):
            continue
        if GLUED_MINUS.match(text, max(0, match.start() - 2), match.start()):
            continue  # "10−412,5": an exponent or a sum, not "minus 412 Komma 5" on its own
        if match["symbol"] is not None:
            if not after.word_ends_at(match.start() - 1):
                continue  # "%.452,5": "452 Komma 5" would leave "%.452", a decimal next time
        elif _leading_point(text, match.start()):
            continue  # "}.452,5": "452 Komma 5" would leave ".452", a decimal on a second run
        left = _HYPHEN_LEFT.search(text, max(0, match.start() - 24), match.start())
        if left is not None and not _hyphen_range_at(text, left.start()):
            continue  # "1-2,5-": no range here, but "1-2 Komma 5" would be one next time
        ratio = _RATIO_BEFORE.search(text, _start_of_ratio(text, match.start()), match.start())
        if ratio is not None and not _ratio_at(text, ratio.start()):
            continue  # "1:2,5:", "11:2,5 N": the ratio is left as printed, so is its number
        if _HYPHEN_AFTER.match(text, match.end()) and not _hyphen_range_at(text, match.start()):
            continue  # "1,0-1" is no range ("3-1" is a score); "1 Komma 0-1" would be one
        if re.match(r":[.,]?\d", text[match.end() : match.end() + 3]) and not _ratio_at(
            text, match.start()
        ):
            continue  # "2,51:1" after "1:": no ratio is read there, so the number stays too
        whole = match["whole"].replace(".", "")
        words = f"{whole} {_DECIMAL_WORD} {' '.join(match['fraction'])}"
        found.append(Candidate(*match.span(), words, _decimal_reason(match.group(), words)))
    for match in _POINT_DECIMAL.finditer(text):
        if _x_left_alone(text, match.end()) or _unit_left_alone(text, match.end()):
            continue
        whole, fraction = match["whole"], match["fraction"]
        if not whole and after.word_ends_at(match.start()):
            # "1 %.452 Komma 5", read from "1 %.452,5" (above), and "1 %.1234", from "1
            # %.1.234": ".452" follows "Prozent" once the units step has read the "%", so it
            # stays, as on a second run (#1082, #1083); after "~", which it reads "etwa " with
            # a space, a second run reads the decimal, so this run does too (#1034)
            continue
        before = text_before(text, match.start())
        if whole and not _sign_before().search(before):
            continue  # "2.5" in running text: a decimal, a date or a version; left as printed
        if not whole and _LINE_END_HYPHEN.search(before):
            continue  # "1-\n.45": the hyphen step decides by the "." after the line break
        if whole and whole != "0" and len(fraction) == 3 and _count_letter().search(before):
            continue  # "N = 1.234": a count with a thousands point (N-de-2)
        words = f"{whole or '0'} {_DECIMAL_WORD} {' '.join(fraction)}"
        found.append(Candidate(*match.span(), words, _decimal_reason(match.group(), words)))
    for match in _LEADING_COMMA.finditer(text):
        if _x_left_alone(text, match.end()) or _unit_left_alone(text, match.end()):
            continue
        before = text_before(text, match.start())
        if _sign_before().search(before) or _VALUE_BEFORE.search(before):
            words = f"0 {_DECIMAL_WORD} {' '.join(match['fraction'])}"
            found.append(Candidate(*match.span(), words, _decimal_reason(match.group(), words)))
    return found


def _unit_power_before(text: str, at: int) -> bool:
    """True if the units step reads a unit and the words of its power up to `at`, where the
    power's number starts: a decimal power's ("m^1,5" is "Meter hoch" and "1,5", #2175)."""
    return any(reading.end == at for reading in readings_of("units", text, "de"))


def _x_left_alone(text: str, end: int) -> bool:
    """True if an "x" follows the number that the units step leaves as printed: then so is
    the number ("2,5x" is read "2 Komma 5 mal" only when the units step reads the x)."""
    return _X_AFTER.match(text, end) is not None and not x_read_after(text, end, "de")


def _unit_left_alone(text: str, end: int) -> bool:
    """True if a unit follows the number that the units step leaves as printed ("Kapitel
    2,55 m"): read "2 Komma 5 5 m", a second run would read "5 m" as "5 Meter". An "x" the
    units step reads after it is no such unit ("12,5x": the x is "mal"). A unit glued by a
    hyphen counts too: "Kapitel 2,5-%" read "2 Komma 5-%" would be "5-Prozent" next time (#1340).
    "%-Pkt." is no such unit: the abbreviations step reads it "Prozentpunkte" (#2918). Nor is
    the "t" of "2,5tCO2", which this step reads itself (#2988)."""
    if PERCENT_POINTS.match(text, end) or emission_at(text, end):
        return False
    follows = _unit_follows(text, end) or (
        text[end : end + 1] == "-" and unit_starts_at(text, end + 1, "de")
    )
    return follows and not _unit_read_after(text, end)


_SPACED = re.compile(r"\s{1,2}")


def _unit_follows(text: str, end: int) -> bool:
    """True if a unit follows the number that ends at `end` (`unit_follows`), but for an
    abbreviation the abbreviations step reads that starts with a unit's letters: the "d" of
    "d. h." is no "Tag", since a second run finds "das heißt" there (#614)."""
    if not unit_follows(text, end, "de"):
        return False
    spaced = _SPACED.match(text, end)
    if spaced is None:
        return True
    found = first_from(readings_of("abbreviations", text, "de"), spaced.end())
    return found is None or found.start != spaced.end()


def x_read_after(text: str, end: int, language: str) -> bool:
    """True if the units step reads the "x" right after the number that ends at `end`, glued
    or after one space, as "times" ("2,5x"). The number is read exactly when the x is (#130):
    a second run, on "2,5 mal", then finds nothing new."""
    at = end + 1 if text[end : end + 1] == " " else end
    found = holding(readings_of("units", text, language), at)
    return found is not None and (found.start, found.end) == (at, at + 1) and text[at] in "xX"


def unit_glued(text: str, at: int, language: str) -> bool:
    """True if the units step reads a unit that starts right at `at`, glued to a power before
    it: "10^2kg" is "10^2 kilograms" after a first run, whose power a second run reads (#1032)."""
    found = first_from(readings_of("units", text, language), at)
    return found is not None and found.start == at


def mixed_with_units(text: str, language: str) -> list[Candidate]:
    """The mixed numbers, each with the unit after it, which the units step reads after a plain
    number only: "5 1/2 h" is "5 and a half hours" (#2685). Borrowing that step's words is bound
    by "A step that proposes another step's reading" in `readings.py`."""
    found = []
    for number in mixed_numbers(text, language):
        if language == "de" and _power_left_after(text, number.end):
            continue
        after = text[number.end : number.end + WINDOW]
        count = "1" if number.replacement.endswith(" 1") else "5"  # "half to 1 hour"
        unit = first_from(readings_of("units", f"{count}{after}", language), 1)
        if unit is not None and unit.start <= 1 + after.startswith((" ", "\u00a0")):
            end = number.end + unit.end - 1
            gap = "" if unit.words.startswith(" ") else " "
            words = f"{number.replacement}{gap}{unit.words}"
            reason = f'"{text[number.start : end]}" read as "{words}"'
            found.append(Candidate(number.start, end, words, reason))
        else:
            found.append(number)
    return found


def read_with_its_unit(text: str, base: int, end: int, language: str) -> bool:
    """True if the units step reads the letter at `base` and its power, which ends at `end`,
    in one unit expression, whatever stands before it: "s⁻¹" in "3 × 10⁸ m s⁻¹" (#2577). It
    is asked of what that step reads, as a pattern for "a number and units" would have to know
    every form of number it knows. A unit read without its power ("2 m^(5)") is none."""
    unit = holding(readings_of("units", text, language), base)
    return unit is not None and unit.end >= end


def unsaid_unit_powers(text: str, language: str) -> list[tuple[int, int]]:
    """Where a power stands that the units step leaves as printed with its unit, a chain or a
    decimal power with a number, colon or "x" glued to it ("2 m^2^3", "2 s^2,5-3"): no part of
    it is read here either (#2281, #2285). Whether a unit stands before it is asked of its
    letters after a "1", as the units step reads nothing there with the power in place."""
    found = []
    for power in UNSAID_UNIT_POWER["," if language == "de" else "."].finditer(text):
        letters = UNIT_LETTERS_BEFORE.search(text, max(0, power.start() - WINDOW), power.start())
        if letters is None:
            continue
        alone = f"1 {letters.group()}"
        if ending_at(readings_of("units", alone, language), len(alone)) is not None:
            found.append(power.span())
    return found


def unit_read_after_per(text: str, position: int, language: str) -> bool:
    """True if `position` lies in a unit the units step reads with no number before it,
    right after "per", "pro" or "je" ("per m³" as "per cubic metre", "pro m³", #230): the
    numbers step then leaves its powers, or a second run would read "per metre cubed".

    A unit read after a number starts right after it, after the space it allows or after a
    hyphen, never right after a word and one space. The text is asked as a second run sees
    it, with the Greek letter the units step writes for a micro sign: "per µm²" is "per μm²"
    then, whose unit it reads."""
    text = text.replace(_MICRO_SIGN, _GREEK_MU)
    found = holding(readings_of("units", text, language), position)
    return (
        found is not None
        and text[found.start - 1 : found.start] == " "
        and text[found.start - 2 : found.start - 1].isalpha()
    )


def _unit_read_after(text: str, end: int) -> bool:
    """True if the units step reads the unit, magnitude letter or "x" right after the number
    that ends at `end`, glued, after the space it allows or after a hyphen ("2,55 m", "1
    %-Hürde", "12,5x", "2,5-%"); not a sign, a "1" it reads as a word, or the micro sign it
    reads as the Greek letter."""
    found = first_from(readings_of("units", text, "de"), end)
    if found is None or found.start - end > 2:
        return False
    if text[end : found.start].strip() and text[end : found.start] != "-":
        return False
    printed = text[found.start : found.end].strip()
    return printed not in (*_UNIT_SIGNS, _MICRO_SIGN) and not printed[:1].isdigit()


_LEADING_POINT = re.compile(r"(?:\A|[^\w×]|(?<!\d)[xX])\.\Z")  # a point that would start a decimal


def _leading_point(text: str, start: int) -> bool:
    """True if the point right before `start` would start a decimal on a second run: "}.452,5"
    leaves ".452" once "452,5" is read, and so may "x.452,5" once the units step reads the "x"
    as "mal". Not the point of an abbreviation the abbreviations step reads in full: "Max." is
    "Maximal" then, whose "x" is never "mal", so "Max.452,5" reads as "Max. 452,5" (#1339)."""
    if not _LEADING_POINT.search(text, max(0, start - 2), start):
        return False
    return read_in_full_to(text, start, "de") is None


_RATIO_BEFORE = re.compile(r"(?<![\d,])\d+(?:,\d+)?:\Z")
_HYPHEN_AFTER = re.compile(r"-\n?\d")
_HYPHEN_LEFT = re.compile(r"(?<![\d.,])\d[\d.,]*-\n?\Z")  # a number and a hyphen before


def _hyphen_range_at(text: str, start: int) -> bool:
    """True if `_ranges` reads the hyphen range that starts at `start`."""
    match = _HYPHEN_RANGE.match(text, start)
    if match is None or _x_left_alone(text, match.end()) or standard_year(text, match):
        return False
    end = match.end()
    if GLUED_LETTER.match(text, end) and text[end] not in "xX" and not unit_glued(text, end, "de"):
        # "1-3a" is a label's or a code's; but "1-3cm" is a range, as a second run reads "1-3
        # Zentimeter", and as "1–3cm" is (#1932). A glued "x" is `_x_left_alone`'s
        return False
    if match["a"].count(".") == 1 and _sign_before().search(text_before(text, start)):
        return False  # "= 1.234-1998": a point decimal, left as printed with what joins it
    if "." in match["a"]:
        # a thousands number before the hyphen starts a range whichever side is larger: one
        # read "1 234" (`_thousands`) leaves "234-1234" to a second run, a range there (#1934)
        return True
    left = _value(match["a"])
    hundreds = _HUNDRED_BEFORE.search(text, max(0, start - 16), start)
    if hundreds and match["a"].isdigit() and len(match["a"]) <= 2:
        left += 100 * int(hundreds[1])  # "12 hundert 34-1234" is the year 1234 read (#253)
    return left < _value(match["b"]) or short_year_range(text, start, left, match["b"])


_HUNDRED_BEFORE = re.compile(r"(?<![\d.,])(1[1-9]) hundert \Z")


def _start_of_ratio(text: str, at: int) -> int:
    """Where the digits (and decimal comma) before the colon that ends at `at` start (`at`
    if no colon ends there): a ratio's first number is judged whole, however long (#1337),
    and only that run is walked, so the look-back stays linear."""
    if text[at - 1 : at] != ":":
        return at
    at -= 1
    while at > 0 and (text[at - 1].isdecimal() or text[at - 1] == ","):
        at -= 1
    return at


def _ratio_at(text: str, start: int) -> bool:
    """True if `_ratios` reads the ratio that starts at `start`."""
    match = _RATIO.match(text, start)
    return match is not None and not _unit_left_alone(text, match.end())


def _decimal_reason(printed: str, words: str) -> str:
    return f'decimal "{printed}" read as "{words}"'


def _label_runs(text: str) -> Iterator[re.Match[str]]:
    """The dotted numbers after a label ("Abschnitt 2.5", "Abb. 3.1"), with their label."""
    for match in _LABEL_RUN.finditer(text):
        if match["label"] is None:
            yield match
            continue
        label = match["label"].lower()
        if label in _EXAMPLE_LABELS and _ZUM_BEFORE.search(text, 0, match.start()):
            # "zum Beispiel" is a phrase, not a label: "z. B. 3.5" reads "zum Beispiel 3.5"
            # on the first run, so a second run must not read "Punkt" there (#1409)
            continue
        if label in _SHORT_LABELS if match["dot"] else label in _LABELS:
            yield match


def _labelled(text: str) -> tuple[list[Candidate], list[tuple[int, int]]]:
    """The points of a label's numbers read "Punkt", and the label runs left as printed."""
    found = []
    kept = []
    for match in _label_runs(text):
        end = match.end("run")
        if (
            _LABEL_JOINED_AFTER.match(text, end)
            or _x_left_alone(text, end)
            or _unit_left_alone(text, end)
        ):
            # what joins it stays too: "Abschnitt 1.234-2011" is no range "1.234 bis 2011",
            # which a second run would read "1 Punkt 234 bis 2011" (#253)
            joined = _JOINED_TAIL.match(text, end)
            kept.append((match.start("run"), joined.end() if joined else end))
            continue  # "Abschnitt 2.51:1": the new digits would join differently next time
        offset = match.start("run")
        for dash in _RUN_DASH.finditer(match["run"]):
            start, end = offset + dash.start(), offset + dash.end()
            sign, run = dash.group().strip(), match["run"]
            reason = f'"{sign}" in "{run}" after "{match["label"]}" read as "bis"'
            found.append(Candidate(start, end, " bis ", reason))
        for point in _POINT.finditer(match["run"]):
            start = offset + point.start()
            found.append(
                Candidate(
                    start,
                    start + 1,
                    " Punkt ",
                    f'"." in "{match["run"]}" after "{match["label"]}" read as "Punkt"',
                )
            )
    return found, kept


def _in_round_bracket(text: str, start: int) -> bool:
    """True if `start` stands inside a round bracket that closes after it, inner brackets
    skipped: "(Projekt 12.345)", "(12.345-mal)", "(Projekt 12.345 (Müller, 2019))"."""
    depth = 0
    for position in range(start - 1, _window_back(text, start, 200) - 1, -1):
        if text[position] == ")":
            depth += 1
        elif text[position] == "(":
            if not depth:
                break
            depth -= 1
    else:
        return False
    depth = 0
    for char in text[start : _window_ahead(text, start, 200)]:
        if char == "(":
            depth += 1
        elif char == ")":
            if not depth:
                return True
            depth -= 1
    return False


def _thousands(
    text: str,
    worded: Container[int] = (),
    after: _AfterNumber | None = None,
    removed: Removed | None = None,
) -> list[Candidate]:
    found = []
    removed = removed or Removed(text, "de")
    for match in _THOUSANDS.finditer(text):
        if _x_left_alone(text, match.end()) or _unit_left_alone(text, match.end()):
            continue  # "1.234abc"; "1.234Å" is read, as the units step reads the unit
        if match["symbol"] is not None:
            if _symbol_left(text, match, after):
                continue  # "%.1.234": "1234" would leave "%.1234", a decimal next time
        elif _leading_point(text, match.start()):
            continue  # "}.1.234": "1234" would leave ".1234", a decimal on a second run (#253)
        number = match.group()
        value = int(number.replace(".", ""))
        # a year word before it, not a year joined by a dash: "im 1234–1.234" reads "12 hundert
        # 34 bis 1234", where a second run sees no year before "1234" either
        if 1100 <= value <= 1999 and _is_year(text, *match.span(), [], worded, removed):
            # "von 1.500 auf", "um 1.200": read as "15 hundert", which a second run leaves
            # alone; read "1500", a second run would see a year there (D-479)
            words = year_words(value)
            found.append(
                Candidate(*match.span(), words, f'"{number}" read as "{words}" after a year word')
            )
            continue
        if _point_decimal(text, match.start(), number):
            continue  # "M = 2.345": a point decimal, read by N-de-1 (or left as printed)
        # in round brackets "(12.345)" reads "(12 345)", as the voice reads "1 234" well: read
        # "(12345)", "(Projekt 12345)" or "(12345-mal)", the citations step would take it for
        # an identifier on a second run (#285). So does a count a second run would read as a
        # year: "gab 1.500 weitere" is "gab 1 500 weitere", not "15 hundert" (#1688)
        spaced = _in_round_bracket(text, match.start()) or (
            1100 <= value <= 1999 and _bare_year(text, *match.span(), removed, after, worded)
        )
        words = number.replace(".", " " if spaced else "")
        found.append(Candidate(*match.span(), words, f'"{number}" read as the number "{words}"'))
    return found


# --- N-de-3 years ----------------------------------------------------------------------------
# not before a ratio or a decimal, printed or read ("1234:1" is "1234 zu 1" after the first
# run, "1687,5" is "1687 Komma 5": a year has no decimal part, #2127), nor before a hyphen and
# a decimal ("1500-1,0", #2860)
_YEAR = re.compile(
    r"(?<![^\WxX])(?<![,/:^\u2212-])" + STOP_DE + r"(?P<year>1[1-9]\d\d)(?P<er>er)?"
    r"(?![^\WxX]|/|:(?!=)|[.,]\d|-\d+,\d|\s+zu\s+[.,]?\d|\s+" + _DECIMAL_WORD + r"\s+\d)"
)
_DECADE = re.compile(
    r"(?<![^\WxX])(?:(?<![,/:^\u2212])|(?<=\der/))" + STOP_DE + r"(?P<year>1[1-9]\d0)er(?![^\W\d_])"
)


# "1990er–2000er Jahre" (#2757)
_DECADES_DASH = re.compile(r"\s?[\u2013\u2014-]\s?(?=(?:1\d|20)\d0er)")


def _years(
    text: str,
    worded: Container[int] = (),
    forced: Mapping[tuple[int, int], bool] | None = None,
    spots: dict[tuple[int, int], bool] | None = None,
    after: _AfterNumber | None = None,
    removed: Removed | None = None,
) -> list[Candidate]:
    """The years read in hundreds. A number that may as well be a count (`_year_or_count`)
    is put in `spots`, where one is given, with whether the rule leaves it a count;
    `forced` says for such a number whether it is a count, whatever the rule says. `after`
    reads what a second run sees after a number (`_bare_year`), past what `removed` finds
    removed after it."""
    asked = forced is not None or spots is not None
    found = []
    spans: list[tuple[int, int]] = []
    removed = removed or Removed(text, "de")
    for match in _DECADE.finditer(text):
        start, end = match.span("year")
        words = year_words(int(match["year"]))
        found.append(Candidate(start, end, words, f'decade "{match.group()}" read as "{words}er"'))
        spans.append((start, end))
        dash = _DECADES_DASH.match(text, match.end())
        if dash is not None:
            found.append(Candidate(*dash.span(), " bis ", "a range of decades"))
    for match in _YEAR.finditer(text):
        if match["er"]:
            continue  # a decade, above
        start, end = match.span("year")
        round_year = end - start == 4 and text[end - 2 : end] == "00"
        if round_year and _power_left_after(text, end) and not _unit_follows(text, end):
            continue  # "1500 n²": after "15 hundert " a second run would read the power (#2758)
        year = _is_year(text, start, end, spans, worded, removed) or _bare_year(
            text, start, end, removed, after, worded
        )
        if asked and _year_or_count(text, start, end, removed, worded):
            if spots is not None:
                spots[start, end] = not year
            if forced is not None:
                year = not forced.get((start, end), not year)
        if not year or _x_left_alone(removed.seen_after(end), end):
            continue
        words = year_words(int(match["year"]))
        found.append(Candidate(start, end, words, f'year "{match["year"]}" read as "{words}"'))
        spans.append((start, end))
        spans.sort()
    # the year after a hyphen range's year: "von 1500-1998" reads "15 hundert bis 19 hundert
    # 98", as with an en dash, not "bis 1998", a year on a second run after "bis" (#253)
    for start, end in list(spans):
        right = _HYPHEN_YEAR.match(text, end)
        if (
            right is not None
            and _hyphen_range_at(text, start)
            and not _x_left_alone(text, right.end())
        ):
            words = year_words(int(right["year"]))
            reason = f'year "{right["year"]}" read as "{words}"'
            found.append(Candidate(*right.span("year"), words, reason))
    return found


_HYPHEN_YEAR = re.compile(r"-\n?(?P<year>1[1-9]\d\d)(?![\d_]|[⁺⁻^]|[.,:/]\d|[^\WxX])")


# --- N-de-4 ranges ---------------------------------------------------------------------------
# after a time too: "13:30 Uhr–15:00 Uhr" reads "13 Uhr 30 bis 15 Uhr"
# after a number's power: "10⁶–10⁷" is "10 hoch 6 bis 10 hoch 7" ("x²–1" is a formula)
# a hyphen-minus, as PDF text often prints the dash, or a minus sign, as LaTeX sets one typed in
# math mode, only unspaced between two powers of ten: "10⁴-10⁶ K" (#1243), "10⁴−10⁶ K" (#1288),
# while "10⁴ - 10⁶" and "2²-1" may be a difference, and "110⁴", "3,10⁴" or "x10⁴" is no power
# of ten
_DASH_RANGE = re.compile(
    r"(?P<dash>(?:(?<=\d)|(?<=\bUhr)|"
    + AFTER_A_POWER
    + r")(?:\s*[\u2013\u2012]\s*|\u2014)"
    + _RANGE_NUMBER_AHEAD
    + r"|(?:"
    + AFTER_A_POWER_OF_TEN
    + r")[-\u2212]\n?(?=10[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]))"
)
_HYPHEN_RANGE = re.compile(
    # "VDE 0100-410", a standard and its part (#3116)
    r"(?<!\bVDE )(?<!\bDIN )(?<!\bISO )(?<!\bIEC )(?<!\bEN )(?<![^\WxX])(?<![,/:^\u2212-])"
    + _STOP_OR_SYMBOL
    + r"(?<!-\n)(?P<a>\d{1,3}(?:\.\d{3})+|\d{1,4}(?:,\d+)?)(?P<dash>-\n?)"
    r"(?P<b>\d{1,3}(?:\.\d{3})+|\d{1,4}(?:,\d+)?)"
    r"(?:(?![^\WxX]|[/:-]|[.,]\d)|(?=" + GLUED_LETTER.pattern + "))"
)


def _ranges(
    text: str, worded: Container[int] = (), after: _AfterNumber | None = None
) -> list[Candidate]:
    found = []
    for match in _DASH_RANGE.finditer(text):
        start, end = match.span("dash")
        if _FILE_AFTER.match(text, end):
            continue  # "15.12.1983 – 1 BvR 209/83": the dash leads to a court's file number
        if _power_read_as_word(text, start, worded) and _year_after_bis(text, end):
            # "x^2–1234" is "x Quadrat bis 1234" after the first run, whose "1234" a second
            # run reads as a year; so the dash stays as printed, as after "x²" (#1082)
            continue
        found.append(Candidate(start, end, " bis ", range_reason(text, start, end, "bis")))
    for match in _HYPHEN_RANGE.finditer(text):
        if not _hyphen_range_at(text, match.start()) or _symbol_left(text, match, after):
            continue  # "3-1" is a score or a code, not a range
        start, end = match.span("dash")
        found.append(Candidate(start, end, " bis ", range_reason(text, start, end, "bis")))
    return found


def _symbol_left(text: str, match: re.Match[str], after: _AfterNumber | None) -> bool:
    """True if `match` stands after a full stop glued to a symbol (`_STOP_OR_SYMBOL`) that the
    units step leaves as printed: "%.1.234" with no number before the "%" stays, while "1
    %.1.234" is "ein Prozent.1234", as a second run reads "ein Prozent.1.234" (#1083). So does
    one whose words end in a space ("A~.3/4" is "A etwa .3/4", #1235)."""
    if match["symbol"] is None:
        return False
    return not (after or _AfterNumber(text)).word_ends_at(match.start() - 1)


_CARET_EXPONENT = re.compile(r"\^[\u2212-]?\d{1,2}\Z")


def _power_read_as_word(text: str, end: int, worded: Container[int]) -> bool:
    """True if a caret power ends at `end` whose exponent the first run reads into a word
    (`worded`): "x^2" as "x Quadrat", "5 m^2" as "5 Quadratmeter", "5 m^-2" as "5 pro
    Quadratmeter". A second run sees no number there, so none for a range to start from
    (#1082)."""
    return _CARET_EXPONENT.search(text, max(0, end - 4), end) is not None and end in worded


def _year_after_bis(text: str, end: int) -> bool:
    """True if a second run reads the number at `end` as a year after "bis" and a word.
    Only a window after `end` is looked at."""
    said = "Quadrat bis "
    return any(c.start == len(said) for c in _years(said + text[end : end + WINDOW]))


class _WordedPowers:
    """Where a caret power ends whose exponent a first run reads into a word: the powers
    rule's "x Quadrat", or the units step's "Quadratmeter" for "m^2"."""

    def __init__(self, after: _AfterNumber, powers: list[Candidate]) -> None:
        self._after = after
        self._ends = {c.end for c in powers if c.replacement.rstrip()[-1:].isalpha()}

    def __contains__(self, end: object) -> bool:
        return isinstance(end, int) and (end in self._ends or self._after.unit_ends_at(end))


def _value(number: str) -> float:
    return float(number.replace(".", "").replace(",", "."))


# --- N-de-5, N-de-6 ordinals and dates ------------------------------------------------------
# the ending of an ordinal after these words ("am dritten", "die dritte")
# the possessives and "kein", which say the case by their own ending: "mit unserem 2. Schritt"
_STEMS = ("kein", "mein", "dein", "sein", "ihr", "unser", "eur")  # (#2822)
_WEAK_EN = frozenset(
    {"den", "dem", "des", "am", "im", "vom", "zum", "zur", "beim", "einem", "einen", "einer"}
    | {"eines", "jeden", "jedem", "diesen", "diesem", "jenen", "jenem"}  # "jeden 2. Tag" (#2819)
    | {"welchen", "welchem"}
    | {stem + ending for stem in _STEMS for ending in ("en", "em", "er", "es")}
)
_WEAK_E = frozenset(
    {"die", "das", "ins", "ans", "aufs", "fürs", "ums", "jede", "jedes", "diese", "dieses"}
    | {"jene", "jenes", "welches"}
)
# "dritte", and "dritten" after a preposition: "jeder 3. Bürger", "in jeder 3. Stadt" (#2819)
_LIKE_DER = frozenset({"der", "jeder", "dieser", "jener", "welcher"})
# "der" is "dritte" ("der 3. Platz"), after a preposition "dritten" ("in der 3. Auflage")
_PREPOSITIONS = frozenset(
    {"in", "an", "auf", "aus", "bei", "mit", "nach", "seit", "von", "zu", "vor", "hinter"}
    | {"über", "unter", "neben", "zwischen", "während", "wegen", "trotz", "gemäß", "laut"}
    | {"bis", "ab", "außer", "innerhalb", "außerhalb"}
)
# nouns read after an ordinal with no article before it, by gender: "1. Auflage" is "erste
# Auflage", "20. Jahrhundert" "zwanzigstes Jahrhundert", "2. Weltkrieg" "zweiter Weltkrieg"
_NOUN_ENDINGS = {
    **dict.fromkeys(
        [
            "Weltkrieg",
            "Platz",
            "Rang",
            "Schritt",
            "Tag",
            "Monat",
            "Teil",
            "Band",
            "Versuch",
            "Durchgang",
            "Messzeitpunkt",
            "Termin",
            "Fall",
            "Grad",
            "Abschnitt",
            "Satz",
        ],
        "er",
    ),
    **dict.fromkeys(
        [
            "Auflage",
            "Ausgabe",
            "Klasse",
            "Stelle",
            "Sitzung",
            "Sitzg",
            "Welle",
            "Messung",
            "Stufe",
            "Runde",
            "Woche",
            "Hälfte",
            "Hypothese",
            "Generation",
            "Ordnung",
            "Wahl",
            "Lesung",
            "Instanz",
            "Person",
            "Version",
            "Studie",
            "Liga",
            "Phase",
            "Ebene",
        ],
        "e",
    ),
    **dict.fromkeys(
        [
            "Jahrhundert",
            "Jh",
            "Jt",
            "Jahrtausend",
            "Mal",
            "Lebensjahr",
            "Semester",
            "Quartal",
            "Kapitel",
            "Experiment",
            "Jahr",
            "Schuljahr",
            "Halbjahr",
            "Treffen",
            "Gesetz",
        ],
        "es",
    ),
}


# "der" before a feminine noun is its genitive or dative: "Sch\u00fcler der neunten Klasse" (#2937)
_FEMININE_NOUN = re.compile(
    r"\w*(?:(?<![Ss]pr)(?<![Ss]chw)ung|heit|keit|schaft|t\u00e4t|tion|sion|(?i:klasse|stufe|woche|stunde"
    r"|minute|sekunde|reihe|strophe|etappe|etage|zeile|spalte|frage|aufgabe|gruppe|liga|szene"
    r"|periode|phase|epoche|dekade|studie|serie|folge|staffel|h\u00e4lfte|halbzeit|zeit|nacht|armee"
    r"|kompanie|republik|dynastie|auflage|ausgabe|person|ebene|schicht|lage|s\u00e4ule|kammer"
    r"|instanz|potenz|sonate|sinfonie|symphonie|novelle|frau|tochter|ehe|geburt|reise|runde|welle"
    r"|stelle|hypothese|ableitung|division|linie|spur|bahn|tabelle|figur|karte|wahl|geige|violine"
    r"|stimme|silbe|konjugation|deklination|ziffer|alternative|variante|version|schule|brigade"
    r"|flotte|br\u00fccke|stra\u00dfe|seite|note|platte|rolle|kurve|krise|reform|dosis|gabe|wurzel|regel"
    r"|kategorie|chance|pause|fahrt|mannschaft))|Art|Tat|Front|Norm|Wand|Hand"
)


def _case_told(ending: str | None, text: str, start: int, noun: str) -> str | None:
    """`ending`, but "en" after "der" before a feminine noun."""
    if ending != "e" or not _FEMININE_NOUN.fullmatch(noun):
        return ending
    previous = _PREVIOUS_WORD.search(_before_read(text, start))
    return "en" if previous and previous["word"].lower() in _LIKE_DER else ending


def _label(word: str, dot: str | bool | None) -> str:
    """The noun an abbreviation with its full stop stands for ("Kap." is "Kapitel")."""
    return _ABBREVIATED_NOUNS.get(word, word) if dot else word


def _abbreviated_nouns() -> dict[str, str]:
    """The abbreviations of the nouns above, without their full stop ("Kap" -> "Kapitel"):
    "12. Kap. 3" reads "zwölftes Kapitel 3", since the abbreviations step reads "Kap." and
    "12. Kapitel" would be an ordinal on a second run."""
    found = {}
    for entry in abbreviations("de") or ():
        if entry.reads in _NOUN_ENDINGS:
            for printed in entry.printed:
                if printed.endswith(".") and printed[:-1].isalpha():
                    found[printed[:-1]] = entry.reads
    return found


# "3. Pers." is a person, which the list reads "Personen" after a count (#2880)
_ABBREVIATED_NOUNS = _abbreviated_nouns() | {
    "Pers": "Person",
    "Kl": "Klasse",
    "Jgst": "Jahrgangsstufe",
    "Div": "Division",
}
# those nouns as `_stops_as_read` puts them before a second full stop: "Jht" for "Jh.."
_STOP_TAKEN = {short + noun[-1]: noun for short, noun in _ABBREVIATED_NOUNS.items()}
# "13 Uhr 30. Jahr" is a second run of "13:30. Jahr": the number after "Uhr" is the minutes.
# Not after a clock time's own "Uhr" ("13:30 Uhr 3. Mai", any space between): there "3." is
# a day, read as a second run reads it after "13 Uhr 30" (#557, #593)
_AFTER_UHR = re.compile(r"\bUhr\s+\Z")
_CLOCK_UHR = re.compile(r"\d[:.]\d\d\s+Uhr\s+\Z")
_UHR_WINDOW = 24  # characters looked back for "Uhr" and the clock time before it


# a word after it, or what a second run sees as one (`_AfterNumber`): a sign the statistics
# or the units step reads, a "1" the units step reads before its unit, a "1/2" read "ein
# halb", a date read as words
@cache
def _ordinal() -> re.Pattern[str]:
    return re.compile(
        # after an en dash too, which `_ordinals` reads only where a range reads it "bis"
        r"(?<![^\WxX])(?<![,/:-])"
        + STOP_DE
        # a thousands point too: "1.998. Jahr" is the 1998th year, never a year (#1877)
        + r"(?P<n>\d{1,3}(?:\.\d{3})+|\d{1,6})\.(?=\s+[^\W\d_]|\s*"
        + _sign_start()
        + r"|\s*"
        + _UNIT_SIGN
        + r"|\s+\d)"
    )


_THOUSANDS_ORDINAL = r"\d{1,3}(?:\.\d{3})+\.(?!\d)"
_THOUSANDS_ORDINAL_AHEAD = re.compile(r"\s*(?=" + _THOUSANDS_ORDINAL + ")")
# a full date ahead: "am 3.4. 12.03.2019" reads the first date too, as a second run, after
# "zwölfter März 2019", would (#303)
_DATE_AHEAD = (
    r"(?:0?[1-9]|[12]\d|3[01])\.(?:0?[1-9]|1[0-2])\.(?:1[5-9]\d\d|20\d\d)"
    r"|(?:1[5-9]\d\d|20\d\d)-\n?(?:0[1-9]|1[0-2])-"
    # ... or a fraction that may be read "ein halb" (`_dates` checks that it is, #310)
    r"|1/\d{1,2}(?!\d)"
    # ... or a number with a thousands point and an ordinal full stop, which a second run sees
    # as the words of an ordinal ("am 3.4. 1.234. Mal"; `_dates` checks that it is, #1890)
    r"|" + _THOUSANDS_ORDINAL
)
# a full dotted date, not glued to more digits: what a hyphen range of dates joins (a third
# date may follow it: "3.4.2019-5.4.2019-7.4.2019")
_FULL_DATE = (
    r"(?:0?[1-9]|[12]\d|3[01])\.(?:0?[1-9]|1[0-2])\.(?:1[5-9]\d\d|20\d\d)"
    r"(?![\d_]|[⁺⁻^]|[.,:/]\d)"
)
# a date without its year that ends a range: "3.4.2019-5.4." (#318); before what a date
# without its year may stand before, so both runs decide alike: a full date, or a fraction
# that `_dates` reads "ein ..." (#332)
_YEARLESS_END = (
    r"(?:0?[1-9]|[12]\d|3[01])\.(?:0?[1-9]|1[0-2])\.(?![\w.,]|\s*(?!" + _DATE_AHEAD + r")\d)"
)
_HYPHEN_YEARLESS_END = re.compile("-" + _YEARLESS_END)
# after a date and a hyphen: the second date of a range ("3.4.2019-5.4.2019", "3.4.-5.4.";
# after a date without its year, `_dates` reads it only if it read that date, #318)
_AFTER_DATE_HYPHEN = r"(?<=\d\.1[5-9]\d\d-)|(?<=\d\.20\d\d-)|(?<=\d\.-)"
_NUMERIC_DATE = re.compile(
    r"(?<![^\WxX])(?:(?<![,/:-])|"
    + _AFTER_DATE_HYPHEN
    + r")"
    + STOP_DE
    + r"(?P<d>0?[1-9]|[12]\d|3[01])\.(?P<m>0?[1-9]|1[0-2])\."
    # a year glued to "-" and a digit stays as printed ("3.4.2019-03-12", #303), unless a
    # full date follows: "3.4.2019-5.4.2019" is a range (#311)
    r"(?:(?P<y>1[5-9]\d\d|20\d\d)(?![\d_]|[⁺⁻^]|[.,:/]\d|-(?!"
    + _FULL_DATE
    + r"|"
    + _YEARLESS_END
    + r")\d)|(?![\w.,]|\s*(?!"
    + _DATE_AHEAD
    # ... or a "1" the units step may read as a word before its unit ("am 3.4. 1 N" is "am
    # 3.4. ein Newton" after the first run; `_dates` checks that it is, #970)
    + r"|1(?![\d.,/]))\d))"
)


def _year_left_alone(text: str, end: int) -> bool:
    """True if a reading that ends in the year is not read: before a unit or an "x" the units
    step leaves as printed ("2019 N" would be the units step's on a second run)."""
    return _unit_left_alone(text, end) or _x_left_alone(text, end)


_RANGE_DASH_BEFORE = re.compile(r"\d\s*[\u2013\u2014]\s*\Z|\d\.\d{4}-\Z|\d\.[\u2013-]\Z")
_DASH_BEFORE = re.compile(r"[\u2013\u2014]\s*\Z")


@cache
def _count_letter() -> re.Pattern[str]:
    """ "N =" or "N gleich" before a number: the statistics step's word for "=" (#1113)."""
    said = words_of("statistics", "de").signs["="]
    return re.compile(_COUNT_LETTER.replace("{equals}", re.escape(said)))


# what a short form read before a number ends in: its full stop, or it is a life's sign (#3064)
_READ_BEFORE = frozenset({".", *LIFE_SIGNS})


def _read_before(text: str, start: int) -> tuple[int, str] | None:
    """Where an abbreviation the abbreviations step reads ends right before `start`, with
    only white space between, its start and its reading: "i. V. m. 2. Alternative" gives the
    start of "i. V. m." and "in Verbindung mit". The reading is the word before an ordinal,
    as a second run sees it ("mit zweiter", #264)."""
    if text[:start].rstrip()[-1:] not in _READ_BEFORE:
        return None
    found = last_before(readings_of("abbreviations", text, "de"), start)
    if found is None or text[found.end : start].strip():
        return None
    return found.start, found.words.strip()


def _before_read(text: str, start: int) -> str:
    """The text before `start` as a second run sees it: an abbreviation the abbreviations
    step reads right before is its reading ("i. V. m. 2." is "in Verbindung mit 2.")."""
    read = _read_before(text, start)
    if read is None:
        return text_before(text, start)
    return text_before(text, read[0]) + read[1] + " "


# "am 3.5. und 4.5.2019": the second date takes the case of the first (#2772)
_DATE_AND = re.compile(
    r"(?<![\w.,/:\u2013-])\d{1,2}\.(?:(?:\s?\d{1,2}\.(?:\s?\d{4})?)?\s(?:und|oder)"
    r"|\s?\d{1,2}\.(?:\s?\d{4})?,)\s\Z"
)


# "am Montag, 3. Mai", "seit Mi., 1.2.2023": the date stands in the weekday's case (#2824)
_ON_A_WEEKDAY = re.compile(
    r"(?<!\w)(?:[Aa]m|[Aa]b|[Bb]is|[Ss]eit|[Vv]om|[Vv]on|[Zz]um)\s(?:[a-zäöüß]+en\s)?"
    r"(?:(?:Mon|Diens|Donners|Frei|Sams|Sonn)tag|Mittwoch|Sonnabend|(?:Mo|Di|Mi|Do|Fr|Sa|So)\.)"
    r",?\s+\Z"
)


# "im 1. Jh. v. Chr. und 2. Jh. n. Chr.": the second takes the case of the first (#3107)
_CENTURY_AND = re.compile(
    r"(?<![\w.,])\d{1,2}\.\sJ(?:h\.|ahrhundert)\s(?:(?:[vn]\.\s?Chr\.|(?:vor|nach)\sChristus)\s)?"
    r"(?:und|oder|bis)\s\Z"
)
# "a. d. 12. Jh.": "aus dem" (#2954)
_OUT_OF_THE = re.compile(r"(?<![\w.])a\.\s?d\.\s\Z")


def _ending(text: str, start: int, *, day: bool = False) -> str | None:
    """The ending an ordinal at `start` takes from the word before it, if one decides it."""
    before = _before_read(text, start)
    if first := _CENTURY_AND.search(before):
        return _ending(before, first.start())
    if day and _RANGE_DASH_BEFORE.search(before):
        return "en"  # "1.3.2020–11.3.2020": the dash is read "bis", as in "bis 11.3.2020"
    if day and (first := _DATE_AND.search(before)):
        return _ending(before, first.start(), day=True)
    if day and _ON_A_WEEKDAY.search(before):
        return "en"
    previous = _PREVIOUS_WORD.search(before)
    if previous is not None and previous["dot"] and previous["word"] == "v":
        return "en"  # "BGH v. 22.06.2011": "v." is "vom"
    if day and previous is not None and previous["dot"] and previous["word"] == "b":
        return "en"  # "v. 1.1.2020 b. 31.12.2023": "b." is "bis" (#2950)
    if day and previous is not None and previous["word"].lower() in ("einschl", "einschließlich"):
        return "en"  # "bis einschl. 31.12.2027" (#2791)
    if _OUT_OF_THE.search(before):
        return "en"
    if previous is None or previous["dot"]:
        return "er" if day else None
    word = previous["word"].lower()
    if word in _WEAK_EN:
        return "en"
    if word in _WEAK_E:
        return "e"
    if word in _LIKE_DER:
        earlier = _PREVIOUS_WORD.search(before, 0, previous.start())
        return "en" if earlier and earlier["word"].lower() in _PREPOSITIONS else "e"
    if day and word == "bis":
        return "en"  # "vom 3. bis 5. Mai"
    if word in _PREPOSITIONS:
        return None  # "in 3. Auflage": the case is not known
    return "er" if day else None


# the prepositions that give a feminine noun with no article its dative ("in dritter Auflage");
# not those that mostly stand before a measured number ("lag bei 3. Phase 2 begann"), nor those
# that may ask for the accusative ("auf 2. Stelle")
_BARE_DATIVE = frozenset({"in", "ab", "aus", "nach", "seit"})
# nouns that say of what kind the noun before them is: "Effekte zweiter Ordnung"
_KINDS = frozenset({"Ordnung", "Generation", "Wahl"})


# after "ein", "sein" with no ending of their own, the noun's gender tells: "sein zweites Buch"
_BARE_ARTICLES = frozenset({"ein", "kein", "mein", "dein", "sein", "ihr", "unser", "euer"})
# "keine 12. Kinder kamen" ends a sentence: after these only a feminine noun is known to go on
_FEMININE_ARTICLES = frozenset({"eine", "welche"} | {f"{stem}e" for stem in _STEMS})
_NOUNS_AFTER_ARTICLE = {
    **dict.fromkeys(
        ("Kind", "Buch", "Ziel", "Spiel", "Beispiel", "Modell", "Bild", "Werk", "Album", "Studium"),
        "es",
    ),
    **dict.fromkeys(("Frage", "Rede", "Tochter", "Reise", "Chance", "Aufgabe", "Gruppe"), "e"),
    **dict.fromkeys(("Weg", "Grund", "Punkt", "Roman", "Film", "Sohn", "Sieg", "Artikel"), "er"),
}


def _after_feminine_article(text: str, start: int) -> bool:
    previous = _PREVIOUS_WORD.search(_before_read(text, start))
    return (
        previous is not None
        and not previous["dot"]
        and previous["word"].lower() in _FEMININE_ARTICLES
    )


def _bare_ending(text: str, start: int, noun: str, after: str) -> str | None:
    """The ending of an ordinal with no article before a feminine noun whose case the word
    before tells ("in dritter Auflage", "Effekte zweiter Ordnung"), or before "Grades" (#2686);
    `after` is what follows the noun: a number there makes it a label ("Phase 2")."""
    if noun == "Grades":
        return "en"
    previous = _PREVIOUS_WORD.search(_before_read(text, start))
    if previous and not previous["dot"] and previous["word"].lower() in _BARE_ARTICLES:
        return _NOUN_ENDINGS.get(noun) or _NOUNS_AFTER_ARTICLE.get(noun)
    if _after_feminine_article(text, start) and _NOUNS_AFTER_ARTICLE.get(noun) == "e":
        return "e"
    if previous is None or previous["dot"] or _NOUN_ENDINGS.get(noun) != "e":
        return None
    if re.match(r"\s*\d", after):
        return None
    word = previous["word"]
    listed = units("de")
    labels = listed.labels if listed else frozenset()
    kind = noun in _KINDS and word[0].isupper() and word.lower() not in labels
    return "er" if word.lower() in _BARE_DATIVE or kind else None


# "25,- \u20ac": a price with no cents, the dash in their place
_WHOLE_PRICE = re.compile(
    r"(?<![\w.,/:-])(?P<euros>\d{1,3}(?:\.\d{3})*|\d+),[-\u2013\u2014]{1,2}\s?(?:\u20ac|EUR(?!\w)|Euro(?!\w)|(?P<mark>DM(?!\w)))"
)


def _whole_prices(text: str) -> list[Candidate]:
    """The prices with a dash for their cents: "25,- \u20ac" is "25 Euro" (#2687)."""
    return [
        Candidate(*m.span(), words, f'price "{m.group()}" read as "{words}"')
        for m in _WHOLE_PRICE.finditer(text)
        for words in [f"{m['euros'].replace('.', '')} {'D-Mark' if m['mark'] else 'Euro'}"]
    ]


# "Q2/2021", "Q3 1998"; not one end of a range ("Q1\u2013Q3/2021")
_QUARTER = re.compile(
    r"(?<![\w.,/:\u2013\u2014-])Q(?P<n>[1-4])(?:(?:/|[ \u00a0])(?P<year>(?:19|20)\d\d)"
    r"|(?:/| ?['\u2019])(?P<short_year>[0-4]\d))"  # "Im Q3/24" (#3118)
    r"(?![\w/:\u2013\u2014-]|[.,]\d)"
)


def _quarter_ending(text: str, start: int) -> str:
    """The ending with no article: "ab zweitem Quartal", else "zweites Quartal"."""
    previous = _PREVIOUS_WORD.search(_before_read(text, start))
    return (
        "em"
        if previous and previous["word"].lower() in {*_BARE_DATIVE, "von", "mit", "bei"}
        else "es"
    )


def _quarters(text: str) -> list[Candidate]:
    """A quarter with its year: "im Q2/2021" is "im zweiten Quartal 2021" (#2692)."""
    return [
        Candidate(*m.span(), words, f'quarter "{m.group()}" read as "{words}"')
        for m in _QUARTER.finditer(text)
        for ending in [_ending(text, m.start()) or _quarter_ending(text, m.start())]
        for year in [int(m["year"] or f"20{m['short_year']}")]
        for words in [f"{ordinal(int(m['n']), ending)} Quartal {year_words(year)}"]
    ]


def _after_preposition(text: str, start: int) -> bool:
    previous = _PREVIOUS_WORD.search(_before_read(text, start))
    return previous is not None and previous["word"].lower() in _PREPOSITIONS


def _date_words(
    text: str, start: int, day: int, month: int, year: str | None, *, paired: bool = False
) -> str | None:
    # the second date of a range is read as after "bis": "bis fünften April" (#318, #334)
    ending = "en" if paired else _ending(text, start, day=True)
    if ending is None and year:
        # "seit 1.1.2020" is "seit erstem Januar 2020"; "in 1.1.2020" is a version
        previous = _PREVIOUS_WORD.search(_before_read(text, start))
        if previous and previous["word"].lower() in ("seit", "ab", "nach"):
            ending = "em"
    if ending is None:
        return None
    words = f"{ordinal(day, ending)} {MONTHS[month - 1]}"
    return f"{words} {year_words(int(year))}" if year else words


# "am 7.IV.1949", the month in Roman capitals (#3118)
_ROMAN_MONTHS = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII")
_ROMAN_MONTH_DATE = re.compile(
    r"(?<![\w.,/\u2013-])(?P<d>0?[1-9]|[12]\d|3[01])\.\s?(?P<m>"
    + "|".join(_ROMAN_MONTHS)
    + r")\.\s?"
    r"(?P<y>1[5-9]\d\d|20\d\d)(?![\w/\u2013-]|[.,]\d)"
)


def _dates(text: str, after: _AfterNumber | None = None) -> list[Candidate]:
    found = []
    after = after or _AfterNumber(text)
    for match in _ROMAN_MONTH_DATE.finditer(text):
        month = _ROMAN_MONTHS.index(match["m"]) + 1
        words = _date_words(text, match.start(), int(match["d"]), month, match["y"])
        if words:
            found.append(_date(match, words))
    for match in iso_dates(text, "de"):
        day, month = int(match["d"]), int(match["m"])
        words = _date_words(text, match.start(), day, month, match["y"])
        if words and not _year_left_alone(text, match.end()):
            found.append(_date(match, words))
    last_date = -1  # where the last date read ends
    read_as_ein: set[int] | None = None  # where a fraction read "ein halb" ... starts
    for match in _NUMERIC_DATE.finditer(text):
        if match["y"] and (end := _HYPHEN_YEARLESS_END.match(text, match.end())):
            ahead = _FRACTION_AHEAD.match(text, end.end())
            if ahead:
                if read_as_ein is None:
                    read_as_ein = _read_as_ein(text)
                if ahead.end() not in read_as_ein:
                    continue  # "3.4.2019-5.4. 1/12": no range, as a second run sees "1 von 12"
            if _unread_ordinal_ahead(text, end.end()):
                continue  # "3.4.2019-5.4. 1.234. Besucher": no range, as on a second run
        dash = text[match.start() - 1 : match.start()]
        # the second date of a range: read only if the date before the dash is ("3.4.-5.4.",
        # "3.4.–5.4.2019", "3.4.2019–5.4."; #318), also across a spaced en dash or hyphen
        # or an em dash ("3.4.2019 – 5.4.", "3.4.—5.4.", "3.4.2019 - 5.4.2019"; #334)
        sep = _PAIR_DASH.search(text, max(0, match.start() - 3), match.start())
        paired = sep is not None and last_date == sep.start()
        after_yearless = (
            dash in ("-", "\u2013") and text[match.start() - 2 : match.start() - 1] == "."
        )
        if after_yearless and not paired:
            continue  # "3.–5.4.", "Abschnitt 3.4.-5.4.": the dash and the date stay, as on main
        if not paired and not match["y"] and dash == "\u2013":
            continue  # "3.–5.4.": a date without its year after a dash is left as printed
        before = text[_window_back(text, match.start(), 8) : match.start()]
        if not paired and _DASH_BEFORE.search(before) and not _RANGE_DASH_BEFORE.search(before):
            continue  # "1.–3.4.2020": no "bis" for the dash, so the date stays too, as on main
        day, month = int(match["d"]), int(match["m"])
        year = int(match["y"]) if match["y"] else 2000  # 29.2. without a year may be any year
        if day > calendar.monthrange(year, month)[1]:
            continue
        if not match["y"] and not paired and _ending(text, match.start()) is None:
            continue  # "3.4." alone is a list or a version; "am 3.4." is a date
        if not match["y"] and (ahead := _FRACTION_AHEAD.match(text, match.end())):
            # "Am 3.4. 1/2 Tag": read when the fraction is read "ein halb", a word that a
            # second run sees after the date (#310); "2/3" keeps its digit, so the date stays
            if read_as_ein is None:
                read_as_ein = _read_as_ein(text)
            if ahead.end() not in read_as_ein:
                continue
        if not match["y"] and _unread_ordinal_ahead(text, match.end()):
            continue  # "am 3.4. 1.234. Besucher": "1 234. Besucher" on both runs, after "3.4."
        one = None if match["y"] else _ONE_AHEAD.match(text, match.end())
        if one is not None and not after.one_read_as_word(one.end()):
            continue  # "am 3.4. 1 und 2": no "1" read "ein" before a unit, so the date stays
        words = _date_words(text, match.start(), day, month, match["y"], paired=paired)
        if words and not _year_left_alone(text, match.end()):
            found.append(_date(match, words, ends=not match["y"] and _opens(text, match.end())))
            last_date = match.end()
            if paired and sep is not None and not _DASH_RANGE.match(text, sep.start()):
                # "3.4.2019-5.4.2019", "3.4.–5.4.", "3.4. – 5.4.": the dash between two dates
                # is read "bis"; an en dash or em dash after a year is the range rule's
                # ("2019–5", "2019 – 5", N-de-4)
                reason = range_reason(text, sep.start(), match.start(), "bis")
                found.append(Candidate(sep.start(), match.start(), " bis ", reason))
            elif dash == "-" and not paired:
                at = match.start() - 1
                reason = range_reason(text, at, match.start(), "bis")
                found.append(Candidate(at, match.start(), " bis ", reason))
    return [
        *found,
        *_dates_in_a_sentence(text, {read.end for read in found}),
        *_deadlines(text),
        *_short_dates(text),
        *_spaced_dates(text),
    ]


# a date without its year in the middle of a sentence (#3043): "ab 1.3. frei", "bis 30.4., jeweils",
# "am 12.1., um 18 Uhr", "Dienstag, 12.1.". At a sentence's end "ab 3.9." may be a version
_GOES_ON_AFTER = (
    r"(?=,\s(?:[a-z\u00e4\u00f6\u00fc]|\d{1,2}(?:[.:]\d\d)?(?:(?:\s?[\u2013-]\s?|\sbis\s)\d{1,2}(?:[.:]\d\d)?)?\s?(?:Uhr|h)(?!\w))|[;)]"
    # no "1/4" or "1 kg" as a second run sees it: "seit 1.3. 1/4 Std."
    r"|\s(?!(?:und|oder|bis|zum)\s(?:zum\s)?\d+\.\s|eine?\s(?:halbe?\b|[A-Z\u00c4\u00d6\u00dc]))"
    r"[a-z\u00e4\u00f6\u00fc])"
)
_DAY_IN_A_SENTENCE = re.compile(
    r"(?:\b(?P<cue>[Aa]b|[Bb]is|[Ss]eit|[Zz]wischen|[Aa]m|[Vv]om|[Zz]um|[Dd]em|[Dd]en)\s"
    r"|\b(?P<weekday>(?:Mon|Diens|Donners|Frei|Sams|Sonn)tag|Mittwoch|Sonnabend|(?:Mo|Di|Mi|Do|Fr|Sa|So)\.),\s"
    r"|(?:(?<=tag,\s)|(?<=woch,\s)|(?<=abend,\s)|(?<=\b[MDFS][oiar]\.,\s))d\.\s"  # "Di., d. 5.3."
    r"|\bget\.\s"  # "getauft am 5.4., gest. 1890" (#3104)
    r"|(?<=\d\.)\s(?P<joined>und|oder)\s(?:am\s|dem\s|den\s)?)"
    r"(?P<d>0?[1-9]|[12]\d|3[01])\.(?P<m>0?[1-9]|1[0-2])\." + _GOES_ON_AFTER
)
_BEFORE_THE_WEEKDAY = re.compile(r"(?<!\w)(?:am|vom|zum|bis|den|ab)\s\Z", re.IGNORECASE)


# "Version 2.1., wie gesagt, bis 2.3. und": the numbers of a version or a chapter
_NUMBERED = re.compile(
    r"(?:Version|Release|Kapitel|Abschnitt|Unterabschnitt|Punkt|Ziffer|Anlage|Tabelle|Abbildung)(?:e?n|e)?\b"
    r"[^;:!?]{0,30}\Z|(?:\bKap|\bAbschn|\bNr|\bZiff|\bTab|\bAbb|\bVers)\.[^;:!?]{0,30}\Z|\u00a7[^;:!?]{0,30}\Z"
)
_JOINED_TO_A_DAY = re.compile(r",?\s(?:und|oder|bis)\s\Z")


def _dates_in_a_sentence(text: str, read: set[int]) -> list[Candidate]:
    """The dates without a year that a word before them and the sentence's going on tell."""
    found = []
    endings: dict[int, str] = {}  # of the dates read here, by where they end
    for match in _DAY_IN_A_SENTENCE.finditer(text):
        day, month = int(match["d"]), int(match["m"])
        if day > calendar.monthrange(2000, month)[1]:
            continue
        before = text[max(0, match.start() - 50) : match.start()]
        cue = (match["cue"] or "").lower()
        if not match["joined"] and _NUMBERED.search(before):
            continue
        if match["joined"]:
            if match.start() not in read | endings.keys():
                continue  # "1.2. und 1.4.": sections
            ending = endings.get(match.start(), "en")
        elif match["weekday"]:
            joint = _JOINED_TO_A_DAY.search(before)
            day_before = endings.get(match.start() - len(joint[0])) if joint else None
            ending = "en" if day_before == "en" or _BEFORE_THE_WEEKDAY.search(before) else "er"
        elif cue in ("ab", "seit", "zwischen"):
            ending = "em"
        else:
            ending = "en"
        first = match.start() - 1  # where a date before "bis" ends
        if cue == "bis" and before[-2:] == ". " and before[-3:-2].isdigit() and first not in read:
            continue  # "1.2. bis 1.4."
        endings[match.end()] = ending
        if match.end() not in read:
            words = f"{ordinal(day, ending)} {MONTHS[month - 1]}"
            found.append(Candidate(match.start("d"), match.end(), words, _day_reason(match, words)))
    return found


# "die 1. Aufl. erschien 1980, die 2. 1985": the other editions, the noun left out (#3091)
_OTHER_EDITION = re.compile(
    r"\bAufl(?:\.|age)\s[^.;!?]{0,40}\d(?P<others>(?:(?:,|\sund)\sdie\s(?P<n>[1-9]\d?)\."
    r"(?=\s(?:1[5-9]|20)\d\d(?!\d))\s\d{4}){1,4})"
)
_EDITION_NUMBER = re.compile(r"\bdie\s(?P<n>\d\d?)\.(?=\s\d{4})")


def _other_editions(text: str) -> Iterator[Candidate]:
    for match in _OTHER_EDITION.finditer(text):
        for number in _EDITION_NUMBER.finditer(text, *match.span("others")):
            words = ordinal(int(number["n"]), "e")
            start = number.start("n")
            yield Candidate(start, number.end(), words, f'"{number["n"]}." read as "{words}"')


# "Anmeldung bis 15.1.": what is due by a day, at the sentence's end too (#3053)
_DEADLINE = re.compile(
    r"\b(?:Anmeldung(?:en)?|Anm\.|Abgabe|Bewerbung(?:en)?|Einsendung|Einreichung|R\u00fcckmeldung"
    r"|Zahlung|zahlbar|g\u00fcltig|ge\u00f6ffnet|geschlossen)\s(?:nur\s|noch\s|sp\u00e4testens\s)?bis\s"
    r"(?P<d>0?[1-9]|[12]\d|3[01])\.(?P<m>0?[1-9]|1[0-2])\.(?=\s*\Z|[!?])"
)


def _deadlines(text: str) -> Iterator[Candidate]:
    for match in _DEADLINE.finditer(text):
        day, month = int(match["d"]), int(match["m"])
        if day <= calendar.monthrange(2000, month)[1]:
            words = f"{ordinal(day, 'en')} {MONTHS[month - 1]}"
            yield Candidate(match.start("d"), match.end(), words, _day_reason(match, words))


def _day_reason(match: re.Match[str], words: str) -> str:
    return f'date "{match["d"]}.{match["m"]}." read as "{words}"'


# a date with its year in two digits, not in a run of numbers; "15 000" and "15 %" go together
_SHORT_DATE = re.compile(
    r"(?<![\w.,:/^\u2212\u2013-])(?P<d>0?[1-9]|[12]\d|3[01])\.(?P<m>0?[1-9]|1[0-2])\.(?P<y>\d\d)"
    r"(?=\Z|\s|[,;:.!?)](?:[\s)]|\Z))(?!\s*(?:\d{3}(?!\d)|[%‰°]|Uhr\b))"
)
_ON_A_DAY = re.compile(r"(?<!\w)(?:am|vom|v\.|zum)\s\Z", re.IGNORECASE)
# "v. 1.1.24\u201331.12.28" (#3099)
_SHORT_DATES = re.compile(
    r"(?<![\w.,:/^\u2212\u2013-])(?P<d>0?[1-9]|[12]\d|3[01])\.(?P<m>0?[1-9]|1[0-2])\.(?P<y>\d\d)"
    r"\s?[\u2013\u2014-]\s?"
    r"(?P<d2>0?[1-9]|[12]\d|3[01])\.(?P<m2>0?[1-9]|1[0-2])\.(?P<y2>\d\d)"
    r"(?=\Z|\s|[,;:.!?)](?:[\s)]|\Z))(?!\s*(?:\d{3}(?!\d)|[%‰°]|Uhr\b))"
)


def _short_dates(text: str) -> list[Candidate]:
    """ "vom 13.01.15": read only after a word that asks for a date, since "1.2.15" is a version
    or a chapter elsewhere; with one digit for the day or the month only after "am", "vom" and
    "zum". The year stays as printed: the text does not say its century (#2892)."""
    found = []
    for match in _SHORT_DATES.finditer(text):
        if not _ON_A_DAY.search(text, max(0, match.start() - 5), match.start()):
            continue
        days = [(int(match["d"]), int(match["m"])), (int(match["d2"]), int(match["m2"]))]
        both = [_date_words(text, match.start(), d, m, "2000") for d, m in days]
        if all(both) and all(d <= calendar.monthrange(2000, m)[1] for d, m in days):
            said = [(words or "").removesuffix(year_words(2000)) for words in both]
            found.append(_date(match, f"{said[0]}{match['y']} bis {said[1]}{match['y2']}"))
    for match in _SHORT_DATE.finditer(text):
        day, month = int(match["d"]), int(match["m"])
        if day > calendar.monthrange(2000, month)[1]:
            continue
        if len(match["d"] + match["m"]) < 4 and not _ON_A_DAY.search(
            text, max(0, match.start() - 5), match.start()
        ):
            continue
        # as before a full date; the default ending, with no word that decides it, is none here
        words = _date_words(text, match.start(), day, month, "2000")
        if words is None or words.split()[0].endswith("er") or _year_left_alone(text, match.end()):
            continue
        found.append(_date(match, f"{words.removesuffix(year_words(2000))}{match['y']}"))
    return found


# a date printed with spaces, "5. 8. 2019" (#2922), and one without its year before it that it
# gives its year to: "3. 5. bis 4. 6. 2019"
_DAY_AND_MONTH = r"(?P<d{0}>0?[1-9]|[12]\d|3[01])\.{1}(?P<m{0}>0?[1-9]|1[0-2])\."
_NOT_IN_A_RUN = r"(?<![\w.,/:^\u2212\u2013\u2014-])(?<!\d\.\s)(?<!\d\s)"
_SPACED_YEAR = r"(?P<y{}>1[5-9]\d\d|20\d\d)(?![\w\u207a\u207b^]|[.,:/-]\d)"
_DATE_JOIN = r"\s?[\u2013\u2014-]\s?|,\s|\s(?:bis(?:\szum)?|und|oder)\s"
_SPACED_DATE = re.compile(
    _NOT_IN_A_RUN
    + r"(?:"
    + _DAY_AND_MONTH.format(1, r"\s")
    + r"(?:\s?(?P<y1>1[5-9]\d\d|20\d\d))?(?P<join>"
    + _DATE_JOIN
    + r"))?(?:"
    + _DAY_AND_MONTH.format(2, r"\s")
    + r"\s?"
    + _SPACED_YEAR.format(2)
    + "|"
    + _DAY_AND_MONTH.format(3, "")
    + r"\s?"
    + _SPACED_YEAR.format(3)
    + ")"
)
# without a year only "am", "vom" and "zum" make it a date, or a date before it, and only where
# the sentence goes on with no other day: "am 3. 4. Mai" is a list of days (#1374)
_ON_A_SPACED_DAY = re.compile(r"(?<!\w)(?:[Aa]m|[Vv]om|v\.|[Zz]um)\s(?=\d{1,2}\.\s\d)")
_SPACED_DAY = re.compile(
    _DAY_AND_MONTH.format("", r"\s")
    + rf"(?:(?P<join>{_DATE_JOIN})(?={_DAY_AND_MONTH.format(4, chr(92) + 's')})"
    + rf"|(?=[,;)]|\s(?!(?:[a-zäöüß]+\s)?(?:{'|'.join(MONTHS)}))"
    # ... "zum 1. 2. und 3. Mal" and "1/2", also as a second run sees them
    + r"(?!(?:und|oder|bis)\s(?:zum\s)?(?:\d|[a-zäöüß]+te[nrs]?\s)|ein\s(?:halb|[a-zäöüß]+tel)\b)"
    + r"[a-zäöü]))"
)


def _spaced_dates(text: str) -> list[Candidate]:
    """ "am 5. 8. 2019" and "vom 3. 5. bis 4. 6. 2019", read as without the spaces (#2922)."""
    found = []

    def add(span: tuple[int, int], day: str, month: str, year: str | None, paired: bool) -> bool:
        if int(day) > calendar.monthrange(int(year or 2000), int(month))[1]:
            return False
        words = _date_words(text, span[0], int(day), int(month), year, paired=paired)
        if words is None or _year_left_alone(text, span[1]):
            return False
        reason = f'date "{text[slice(*span)]}" read as "{words}"'
        found.append(Candidate(*span, words, reason))
        return True

    for m in _SPACED_DATE.finditer(text):
        n = "2" if m["d2"] else "3"
        dash = (m["join"] or "").strip() in ("-", "\u2013", "\u2014")
        if not m["d1"] and not re.search(r"\s", m.group()):
            continue  # "5.8.2019", read above
        end = m.end("y1") if m["y1"] else m.end("m1") + 1
        first = m["d1"] and add((m.start("d1"), end), m["d1"], m["m1"], m["y1"], False)
        if dash and not first:
            continue
        read = add((m.start(f"d{n}"), m.end(f"y{n}")), m[f"d{n}"], m[f"m{n}"], m[f"y{n}"], dash)
        if dash and read:
            at = m.span("join")
            found.append(Candidate(*at, " bis ", range_reason(text, *at, "bis")))
    for lead in _ON_A_SPACED_DAY.finditer(text):
        at = lead.end()
        while (m := _SPACED_DAY.match(text, at)) is not None:
            dash = text[at - 2 : at].strip()[-1:] in ("-", "\u2013", "\u2014")
            if not add((at, m.end("m") + 1), m["d"], m["m"], None, dash):
                break
            if (m["join"] or "").strip() in ("-", "\u2013", "\u2014"):
                reason = range_reason(text, *m.span("join"), "bis")
                found.append(Candidate(*m.span("join"), " bis ", reason))
            at = m.end()
            if not m["join"]:
                break
    return found


_FRACTION_AHEAD = re.compile(r"\s*(?=1/)")
_ONE_AHEAD = re.compile(r"\s*(?=1(?![\d.,/]))")


def _unread_ordinal_ahead(text: str, end: int) -> bool:
    """True if a number with a thousands point and an ordinal full stop follows `end` that the
    ordinals rule leaves ("1.234. Besucher" with no article): a second run sees its digits
    after a date there, not the words of an ordinal. Only the text from `end` on is looked at
    (the date before decides nothing of the ordinal), so a date ahead of it is looked at in a
    shorter text, and long blocks stay linear."""
    ahead = _THOUSANDS_ORDINAL_AHEAD.match(text, end)
    if ahead is None:
        return False
    at = ahead.end() - end
    return not any(c.start == at for c in _ordinals(text[end : end + 2 * WINDOW]))


@cache
def _sign_ahead() -> re.Pattern[str]:
    return re.compile(r"\s*(?=" + _sign_start() + ")")


_UNIT_SIGN_AHEAD = re.compile(r"\s*(?=" + _UNIT_SIGN + ")")
_DIGIT_AHEAD = re.compile(r"\s*(?=\d)")
_SPACES = re.compile(r"\s*")
_ARROW_AHEAD = re.compile(DOUBLE_ARROW)


_LETTER_BUT_X = re.compile(r"[^\W\d_xX]")


class _AfterNumber:
    """What a second run sees right after a number where the first run sees no word: the
    words of a sign the statistics step reads ("<" is "kleiner als"), of a "1" the units
    step reads before its unit ("1 N" is "ein Newton"), of a fraction read with "ein"
    ("1/2" is "ein halb"), or of a date ("3.4.2019" is "dritter April 2019"). `printed` is
    the block's text before the arrows are joined, as the statistics step reads it."""

    def __init__(self, printed: str) -> None:
        self.printed = printed
        self._ein: set[int] | None = None  # `_read_as_ein` of the text the rules read
        self._dates: dict[int, str] | None = None  # the dates read in it, by their start
        self._unit_ends: frozenset[int] | None = None

    def _sign_at(self, at: int) -> Reading | None:
        return holding(readings_of("statistics", self.printed, "de"), at)

    def word(self, text: str, end: int) -> str | None:
        """The first word a second run sees after `end`, or None."""
        sign = _sign_ahead().match(text, end)
        if sign is not None:
            read = self._sign_at(sign.end())
            words = read.words.split() if read is not None else []
            return words[0] if words else None
        sign = _UNIT_SIGN_AHEAD.match(text, end)
        if sign is not None:
            return self._sign_word(sign.end())
        one = _ONE_AHEAD.match(text, end)
        if one is not None and one.end() > end and self.one_read_as_word(one.end()):
            return "ein"
        digit = _DIGIT_AHEAD.match(text, end)
        if digit is not None and digit.end() > end:
            return self.word_read_at(text, digit.end())
        return None

    def word_read_at(self, text: str, at: int) -> str | None:
        """The first word of a fraction read with "ein" or of a date that starts at `at`, or
        None."""
        if text.startswith("1/", at):
            # "am 3. 1/2 N" is "am 3. ein halb N" after the first run, whose "3." a second run
            # reads "dritten"; "3/4" and "1/12" keep their digit, so the ordinal stays (#1078)
            if self._ein is None:
                self._ein = _read_as_ein(text)
            if at in self._ein:
                return "ein"
        # "am 3. 3.4.2019" is "am 3. dritter April 2019" after the first run, whose "3." a
        # second run reads "dritten" (#1082)
        if self._dates is None:
            self._dates = {c.start: c.replacement for c in _dates(text, self)}
        date = self._dates.get(at, "").split()
        return date[0] if date else None

    def word_ends_at(self, end: int) -> bool:
        """True if what the units step reads as words ends at `end` with a letter, glued to
        what follows ("%" before ".452" is "Prozent.452"), not with a space ("etwa .5")."""
        found = holding(readings_of("units", self.printed, "de"), end - 1)
        return found is not None and found.end == end and not found.words[-1:].isspace()

    def unit_ends_at(self, end: int) -> bool:
        """True if what the units step reads as words ends at `end` ("%" after a number is
        "Prozent", "m^2" "Quadratmeter"): a second run sees a word there (#1082). Not words
        ending in the power's number ("m^4" is "Meter hoch 4", #2176): a second run sees that
        number, which joins a number on as a printed exponent does."""
        if self._unit_ends is None:
            self._unit_ends = frozenset(
                r.end
                for r in readings_of("units", self.printed, "de")
                if not r.words[-1:].isdigit()
            )
        return end in self._unit_ends

    def one_read_as_word(self, at: int) -> bool:
        """True if the units step reads the "1" at `at` as a word before its unit ("1 N" as
        "ein Newton"): a second run sees that word after a date or an ordinal before it
        ("am 3.4. 1 N", #970). No other reading of the units step starts at a digit."""
        found = holding(readings_of("units", self.printed, "de"), at)
        return found is not None and found.start == at and self.printed[at].isdigit()

    def _sign_word(self, at: int) -> str | None:
        """The word the units step reads for the "×", "≈" or "~" at `at`, or None."""
        found = holding(readings_of("units", self.printed, "de"), at)
        if found is None or self.printed[at : at + 1] not in (*_UNIT_SIGNS,):
            return None
        return found.words.strip()

    def unread_arrow(self, text: str, end: int) -> bool:
        """True if an arrow of logic follows `end` that the statistics step leaves as printed."""
        at = _SPACES.match(text, end).end()  # type: ignore[union-attr]
        return _ARROW_AHEAD.match(self.printed, at) is not None and self._sign_at(at) is None

    def arrow_read_after(self, word: str, end: int) -> tuple[int, int, str] | None:
        """The span on the printed text and the words of the arrow after `end` as the
        statistics step reads it once a second run sees `word` (the reading's last word)
        before it, or None. Only a window after `end` is looked at."""
        around = word + self.printed[end : end + WINDOW]
        at = _SPACES.match(around, len(word)).end()  # type: ignore[union-attr]
        read = holding(readings_of("statistics", around, "de"), at)
        if read is None or read.start < len(word):
            return None
        shift = end - len(word)
        return read.start + shift, read.end + shift, read.words


# the dash between the two dates of a range: a hyphen or en dash glued to both, an em dash
# glued or spaced, or an en dash or hyphen with a space on each side (DIN 5008, #334)
_PAIR_DASH = re.compile(r"(?:[\u2013-]| ?\u2014 ?| [\u2013-] )\Z")


def _read_as_ein(text: str) -> set[int]:
    """Where the fractions start that are read in words. After a date only "1/x" is looked
    for, and the fractions read in words that start with "1/" are those read with "ein"
    ("1/2" as "ein halb", up to "1/10"); "1/12" keeps its digits (#310), but before a unit
    ("1/12 Liter" as "ein Zwölftel Liter", #2749)."""
    with_units = {
        c.start for c in fractions_with_units(text, "de") if c.replacement.startswith("ein")
    }
    return with_units | {c.start for c in _fractions(text)}


def _opens(text: str, position: int) -> bool:
    return opens_sentence(text, position, "de")


def _date(match: re.Match[str], words: str, *, ends: bool = False) -> Candidate:
    """`ends`: the date's last full stop ends its sentence too, and stays (#3054)."""
    return Candidate(
        match.start(), match.end() - ends, words, f'date "{match.group()}" read as "{words}"'
    )


# the digits of a decimal read in words ("0 Komma 0 5"): no ordinal ends them ("5. Jahr")
_AFTER_KOMMA = re.compile(r"\b" + _DECIMAL_WORD + r"(?: \d)* \Z")
# ... nor a power read in words ("10-2. Jahr" is "10 hoch minus 2. Jahr" after the first run)
_DATE_BEFORE = re.compile(r"(?<![\d.])\d{1,2}\.\d{1,2}\.\s*\Z")  # a date without its year
_AFTER_HOCH = re.compile(r"\bhoch (?:minus |plus )?\Z")
# ... nor the last part of a dotted number read with "Punkt" ("Kapitel 1.2.3. Tag" is "Kapitel 1
# Punkt 2 Punkt 3. Tag" after the first run, #349); only that reading has a digit before
# "Punkt", so "Der Punkt 3. Mai" keeps its ordinal (#368)
_AFTER_PUNKT = re.compile(r"\d Punkt \Z")
# ... nor a source number the citations step reads ("unter [12]. Studie" is "unter Quelle 12.
# Studie" after the first run; the words are the German wording's, #212)
_AFTER_SOURCE = re.compile(r"\bQuellen? (?:\d+(?:, | und | bis ))*\Z")
# ... nor a note's number: the footnote step introduces a note "Fußnote 1." before its text,
# which may start with a unit ("Fußnote 1. Grad Celsius", #566); printed alike. A job's own
# hint adds its word ("Anmerkung 1. Grad", #2332); "Fußnote" printed in the text stays one.
_FOOTNOTE_WORD = wording_for("de").footnote.split()[0]


_YEAR_LIKE = re.compile(r"1[1-9]\d\d|20\d\d")  # 1100 to 2099
# ... nor the rest of a year read in hundreds ("im Jahr 1998. Jahr" reads "19 hundert 98. Jahr";
# a second run must not read "98." as "achtundneunzigstes", #536)
_AFTER_HUNDRED = re.compile(r"(?<![\d.,])1[1-9] hundert \Z")


def _start_of_white_space(text: str, at: int) -> int:
    """Where the run of white space that ends at `at` starts (`at` if there is none). It walks
    only that run, so the look-back stays linear on a long block."""
    while at > 0 and text[at - 1].isspace():
        at -= 1
    return at


def _window_back(text: str, at: int, size: int) -> int:
    """Where a look-back of `size` characters that ends at `at` starts, a run of white space
    counted as one character: a second run sees one space where PDF text has a long run, so a
    window measured in printed characters would end at another word there (#1337). A wider
    window would only move that edge."""
    while size > 0 and at > 0:
        at = _start_of_white_space(text, at) if text[at - 1].isspace() else at - 1
        size -= 1
    return at


def _window_ahead(text: str, at: int, size: int) -> int:
    """Where a look-ahead of `size` characters that starts at `at` ends, a run of white space
    counted as one character, as in `_window_back`."""
    while size > 0 and at < len(text):
        if text[at].isspace():
            while at < len(text) and text[at].isspace():
                at += 1
        else:
            at += 1
        size -= 1
    return at


def _ordinals(
    text: str, after: _AfterNumber | None = None, footnote: str | None = None
) -> list[Candidate]:
    """The ordinals read in words; `footnote` is the word of the job's own footnote hint,
    after which a number is a note's, as after "Fußnote"."""
    notes = {_FOOTNOTE_WORD, footnote or _FOOTNOTE_WORD}
    found = []
    after = after or _AfterNumber(text)
    # from the last one back: "am 3. 3. Mai" is "am 3. dritter Mai" after the first run, whose
    # first "3." a second run reads "dritten", so the second ordinal's words decide it (#592)
    read_at: dict[int, str] = {}
    # where the digits of each ordinal read start: its place in `found` and its number
    placed_at: dict[int, tuple[int, int]] = {}
    glued: list[tuple[int, int]] | None = None  # the ranges glued to a word's full stop
    labels: list[tuple[int, int]] | None = None  # the label runs ("Abschnitt 1.234")
    for match in reversed(list(_ordinal().finditer(text))):
        n = int(match["n"].replace(".", ""))
        if not 0 < n <= MAX_ORDINAL:
            continue
        if "." in match["n"]:
            if not _thousands_number(text, match.span("n")):
                continue  # "M = 2.345. Mal": a point decimal, which the thousands rule leaves
            if labels is None:
                labels = [m.span("run") for m in _label_runs(text)]
            if any(start <= match.start("n") < end for start, end in labels):
                continue  # "Abschnitt 1.234. Teil": a section number, "1 Punkt 234"
        # the text before as a second run sees it: "5–3. Mai" is "5 bis 3. Mai" then (#1841)
        seen, at = text, match.start()
        if text[at - 1 : at] == "\u2013":
            dash = _range_dash_ending_at(text, at)
            if dash is None:
                continue  # "vom 1.–3. Mai": no range reads the dash "bis", so it stays
            if glued is None:
                glued = glued_to_a_word(after.printed, "de")
            if in_a_glued_run(glued, at):
                continue  # "Haus.5–3. Mai": left whole for the citations step (#1807)
            seen = text_before(text, dash) + " bis "
            at = len(seen)
        if _AFTER_KOMMA.search(text, max(0, match.start() - WINDOW), match.start()):
            continue  # "0 Komma 0 5. Jahr": the decimal ".05" read, not an ordinal
        # a run of white space reads as one space, as a second run sees it (#1319)
        gap = _start_of_white_space(text, match.start())
        date = _DATE_BEFORE.search(text, max(0, gap - 16), gap)
        if (
            date is not None
            and "." not in match["n"]
            and not _decimal_after_sign(text, date.start())
        ):
            # "am 3.4. 3. Mai": the date before is left as printed, and so is this; "am 3.4.
            # 1.234. Mal" is read, and the date with it, as a second run reads both (#1890)
            continue
        window = max(0, match.start() - _UHR_WINDOW)
        if _AFTER_UHR.search(text, window, match.start()) and not _CLOCK_UHR.search(
            text, window, match.start()
        ):
            continue  # "13 Uhr 30. Jahr", from "13:30. Jahr": the minutes, no ordinal (#253)
        if _AFTER_HUNDRED.search(text, max(0, match.start() - 16), match.start()):
            continue  # "19 hundert 98. Jahr", from "1998. Jahr": a year's rest, no ordinal (#536)
        if _AFTER_HOCH.search(text, max(0, match.start() - 16), match.start()):
            continue  # "10 hoch minus 2. Jahr": a power's exponent, not "zweites Jahr"
        if _AFTER_PUNKT.search(text, max(0, match.start() - 8), match.start()):
            continue  # "1 Punkt 2 Punkt 3. Tag": a section number's last part (#349)
        if _AFTER_SOURCE.search(text, max(0, match.start() - WINDOW), match.start()):
            continue  # "Quelle 12. Studie": a source's number ends the sentence
        previous = _PREVIOUS_WORD.search(text_before(text, match.start()))
        if previous is not None and previous["word"] in notes and not previous["dot"]:
            continue  # "Fußnote 1. Grad": the note's number, not "erster Grad" (#566)
        if previous is not None and previous["word"] in _MONTH_FORMS:
            continue  # "März 2019. Auflage": a date's year (read from "12.03.2019. Auflage")
        following = _NEXT_WORD.match(text, match.end())
        ahead = None  # where the digits of an ordinal read right after this one start
        if following is not None:
            noun, noun_dot = following["word"], bool(following["dot"])
            if noun in _STOP_TAKEN:  # "3. Jh..45" is "3. Jht.45" here (`_stops_as_read`)
                noun, noun_dot = _STOP_TAKEN[noun], False
        else:
            # "am 3. < 1" is "am 3. kleiner als 1" after the first run, whose "3." a second
            # run reads "dritten"; a sign the statistics step leaves is no word (#970)
            said = after.word(text, match.end())
            if said is None:
                ahead = _ordinal_ahead(text, match.end(), read_at)
                said = None if ahead is None else read_at[ahead]
            if said is None:
                continue
            noun, noun_dot = said, False
        if opens_sentence(text, match.end(), "de"):
            continue  # "Die 12. Dann mehr": a number ends the sentence (#227, D-530)
        month = noun in _MONTH_FORMS and (noun in MONTHS or noun_dot)
        if previous is not None and _label(previous["word"], previous["dot"]) == _label(
            noun, noun_dot
        ):
            # "Es gilt Satz 2. Satz 3", "Kap. 2. Kap. 3": a label's number, then the same
            # label again, ends the sentence (D-719); "Im Punkt 2. Teil" keeps its ordinal.
            # Abbreviated or not: "Kapitel 14. Kap. 3" is "Kapitel 14. Kapitel 3" on a second
            # run, as "Kapitel XIV. Kap. 3" is; where the abbreviations step leaves "Kap."
            # ("Kap. drei") it is the same label on both runs alike (#1082)
            continue
        told = _ending(seen, at, day=month)
        ending = set_by_word = _case_told(told, seen, at, _label(noun, noun_dot))
        if ending is None and following is not None:
            ending = _bare_ending(seen, at, _label(noun, noun_dot), text[following.end() :][:3])
        if (
            ending is None
            and not _after_preposition(seen, at)
            and not _YEAR_LIKE.fullmatch(match["n"])
        ):
            # a four-digit year before a noun with no word that sets the ending ends its
            # sentence: "Das war 2019. Kapitel 3" (#265, D-646)
            if noun_dot:
                noun = _ABBREVIATED_NOUNS.get(noun, noun)
            elif noun == "WK":  # "2. WK", read "Weltkrieg" (#2882)
                noun = "Weltkrieg"
            ending = _NOUN_ENDINGS.get(noun) if noun not in ("Jh", "Jt") or noun_dot else None
            if ending != "e" and _after_feminine_article(seen, at):
                ending = None  # "Er bekam eine 2. Kapitel 3 folgt": the noun starts a sentence
        if ending is None:
            continue  # "Es waren 3. Die Studie": no article and no known noun
        if month and n > 31:
            continue
        words = ordinal(n, ending)
        read_at[match.start("n")] = words
        placed_at[match.start("n")] = (len(found), n)
        found.append(
            Candidate(*match.span(), words, f'ordinal "{match.group()}" read as "{words}"')
        )
        if ahead is not None and set_by_word is not None:
            # "am 3. 4. Mai": the word before the first ordinal sets the case of both, so the
            # second shares its ending ("am dritten vierten Mai", not "vierter", #1374)
            place, second = placed_at[ahead]
            read = found[place]
            said = ordinal(second, set_by_word)
            read_at[ahead] = said
            printed = text[read.start : read.end]
            found[place] = Candidate(
                read.start, read.end, said, f'ordinal "{printed}" read as "{said}"'
            )
    return found[::-1]


# ordinals before one word that share its case: "vom 12.\u201314. M\u00e4rz", "am 3., 4. und 5. Mai"
# (#2660), "im 19. und 20. Jahrhundert", "im 18./19. Jh." (#2672)
_ORDINAL_LIST = re.compile(
    r"(?<![\w.,/:\u2013-])(?P<list>\d{1,3}\.(?:,\s\d{1,3}\.)*)"
    r"(?P<join>\s?[\u2013/-]\s?|,?\s(?:bis|und|oder|u\.)\s)"
    r"(?P<last>\d{1,3})\.(?=\s(?P<word>[^\W\d_]+)(?P<dot>\.)?(?![\w-]))"
)
_JOINS = {"/": "und", "u.": "und", "-": "bis", "\u2013": "bis"}
_NUMBER_LIST_BEFORE = re.compile(r"\d[.,]*\s+\Z")  # "am 3.4. 3.\u20135. Mai"


# "3., überarb. Aufl.": the ordinal before a comma and the edition's adjectives (#2828)
_EDITION = re.compile(
    r"(?<![\w.,/-])(?P<n>[1-9]\d?)\.(?=,\s(?:[a-zäöüß]+\.?,?\s){1,6}Aufl(?:age|\.))"
)


def _edition_ordinals(text: str) -> Iterator[Candidate]:
    for match in _EDITION.finditer(text):
        words = ordinal(int(match["n"]), _ending(text, match.start()) or "e")
        yield Candidate(*match.span(), words, f'ordinal "{match.group()}" read as "{words}"')


# the day after a range of months, whose dash is read "bis": "vom 3. Januar\u20135. März" (#2876)
_MONTH_READ = rf"(?:(?:{'|'.join(MONTHS)})(?![\w.])|(?:{'|'.join(sorted(_MONTH_FORMS))})\.)"
_DAY_AFTER_MONTHS = re.compile(
    rf"(?<![\w.])\d{{1,2}}\.\s{_MONTH_READ}\s?[\u2013\u2014-]\s?(?P<day>(?:0?[1-9]|[12]\d|3[01])\.)"
    rf"(?=\s{_MONTH_READ})"
)


def _days_after_months(text: str) -> Iterator[Candidate]:
    for match in _DAY_AFTER_MONTHS.finditer(text):
        words = ordinal(int(match["day"][:-1]), "en")
        yield Candidate(*match.span("day"), words, f'ordinal "{match["day"]}" read as "{words}"')


def _ordinal_lists(text: str, footnote: str | None = None) -> list[Candidate]:
    """Rising ordinals before one word, joined by commas and a dash, a slash, "bis", "und" or
    "oder", with the ending the word before them sets for all: "vom zw\u00f6lften bis vierzehnten
    M\u00e4rz", "im neunzehnten und zwanzigsten Jahrhundert". Where no word before sets it, a noun
    after them does as for one ordinal. Otherwise they stay with `_ordinals`, as they do after
    a month ("M\u00e4rz 3. bis 5. Mai"), a number or the word of a footnote, whose number the
    first is."""
    not_before = _MONTH_FORMS | {_FOOTNOTE_WORD, footnote or _FOOTNOTE_WORD}
    found = []
    for match in _ORDINAL_LIST.finditer(text):
        word, dot = match["word"], bool(match["dot"])
        month = word in _MONTH_FORMS and (word in MONTHS or dot)
        numbers = [int(n) for n in re.findall(r"\d+", match["list"])] + [int(match["last"])]
        if numbers[0] == 0 or any(a >= b for a, b in pairwise(numbers)):
            continue
        if (month and numbers[-1] > 31) or opens_sentence(text, match.end(), "de"):
            continue
        before = text_before(text, match.start())
        previous = _PREVIOUS_WORD.search(before)
        if (previous and previous["word"] in not_before) or _NUMBER_LIST_BEFORE.search(before):
            continue
        told = _ending(text, match.start(), day=month)
        ending = _case_told(told, text, match.start(), _label(word, dot)) or _bare_ending(
            text, match.start(), _label(word, dot), text[match.end("word") + dot :][:3]
        )
        if ending is None and (previous is None or previous["word"].islower()):
            if _after_preposition(text, match.start()):
                continue
            noun = _ABBREVIATED_NOUNS.get(word, word) if dot else word
            ending = _NOUN_ENDINGS.get(noun) if noun not in ("Jh", "Jt") else None
        if ending is None:
            continue
        *first, last = (ordinal(n, ending) for n in numbers)
        join = match["join"].strip(", ")
        words = f"{', '.join(first)} {_JOINS.get(join, join)} {last}"
        reason = f'ordinals "{match.group()}" read as "{words}"'
        found.append(Candidate(*match.span(), words, reason))
    return found


def _thousands_number(text: str, span: tuple[int, int]) -> bool:
    """True if the thousands rule reads the number at `span` as one number (`_thousands`)."""
    match = _THOUSANDS.match(text, span[0])
    if match is None or match.span() != span or match["symbol"] is not None:
        return False
    if _leading_point(text, span[0]):
        return False
    return not _point_decimal(text, span[0], text[span[0] : span[1]])


def _point_decimal(text: str, start: int, number: str) -> bool:
    """True if `number`, a thousands number at `start`, is a point decimal after a sign
    ("M = 2.345"), not a count ("N = 2.345")."""
    before = text_before(text, start)
    return (
        number.count(".") == 1
        and _sign_before().search(before) is not None
        and not _count_letter().search(before)
    )


def _decimal_after_sign(text: str, start: int) -> bool:
    """True if the number at `start`, two short parts and a full stop, is a point decimal after
    a sign and no date without its year: "p < 0.05. 2. Messung" is "0 Komma 0 5. zweite
    Messung" on both runs, as after "0,05" (#2273)."""
    return (
        _POINT_DECIMAL.match(text, start) is not None
        and _sign_before().search(text_before(text, start)) is not None
    )


def _range_dash_ending_at(text: str, end: int) -> int | None:
    """Where the dash starts that the ranges rule reads "bis" (`_DASH_RANGE`, not before a
    court's file number) and that ends at `end`, if one does."""
    for match in _DASH_RANGE.finditer(text, max(0, end - WINDOW), end + 1):
        if match.end("dash") == end and not _FILE_AFTER.match(text, end):
            return match.start("dash")
    return None


def _ordinal_ahead(text: str, end: int, read_at: Container[int]) -> int | None:
    """Where the digits of the ordinal read right after `end`, past white space, start."""
    digit = _DIGIT_AHEAD.match(text, end)
    if digit is not None and digit.end() > end and digit.end() in read_at:
        return digit.end()
    return None


# --- N-de-7 fractions, N-de-8 ratios and times ----------------------------------------------
_FRACTION = re.compile(
    # "\u00d8 12/15": steel 12 mm thick every 15 cm (#3116)
    r"(?<!\u00d8)(?<!\u00d8 )(?<![^\WxX])(?<![,/:^\u221a\u2212-])"
    + _STOP_OR_SYMBOL
    + r"(?<!-\n)(?P<n>\d{1,3})/(?P<d>\d{1,3})(?![^\WxX]|[/:⁺⁻^-]|[.,]\d)"
)
_FRACTION_WORDS = {
    2: "halb",
    3: "Drittel",
    4: "Viertel",
    5: "Fünftel",
    6: "Sechstel",
    7: "Siebtel",
    8: "Achtel",
    9: "Neuntel",
    10: "Zehntel",
}
# "ein halb", "ein Drittel": the readings of a fraction of one, which the sentence cutter keeps
# whole (#482)
FRACTIONS_OF_ONE = frozenset(f"ein {word}" for word in _FRACTION_WORDS.values())
# a number joined to the next one by a dash, colon or slash, by a space, by nothing at all
# ("10⁶3"), or by a word this step reads a dash, colon or slash with
_JOINED_AFTER = re.compile(
    r"\s*[\u2013\u2014\u2012:/-]\s*[.,]?\d|[.,]?\d|\s\d|\s+(?:bis|zu|von)\s+[.,]?\d"
    r"|[⁺⁻^⁰¹²³⁴⁵⁶⁷⁸⁹]"
)
_UNSIGNED = r"\d+(?:,\d+)?"
_RATIO = re.compile(
    r"(?<![^\WxX])(?<![:/,^\u2212-])"
    + _STOP_OR_SYMBOL
    + r"(?<!-\n)(?P<a>"
    + _UNSIGNED
    # a map's scale too, its thousands grouped: "1:25.000" (#2692)
    + r"):(?P<b>(?:(?<=(?<!\d)1:)\d{1,3}(?:\.\d{3})+|"
    + _UNSIGNED
    + r"))"
    # not before another ":", but before a ":=", which is read as words ("2:1:=q", #2860)
    r"(?![^\WxX]|[/^⁺⁻]|:(?!=)|[.,]\d|-\n?\d|\s+Uhr\b)"
)
_TIME = re.compile(
    r"(?<![^\WxX])(?<![:/,-])"
    + STOP_DE
    + r"(?P<h>[01]?\d|2[0-4])[:.](?P<m>[0-5]\d)(?P<uhr>\s+Uhr\b)?(?![^\WxX]|[:/^⁺⁻]|[.,]\d)"
)
# the first time of a range whose "Uhr" stands after the second: "von 9.00 bis 12.30 Uhr" (#2692)
_CLOCK = r"(?:[01]?\d|2[0-4])[:.][0-5]\d"
_TIME_AHEAD = re.compile(
    r"(?:\s*[\u2013\u2014]\s*|\s+(?:bis|und|oder)\s+|(?P<hyphen>-))"
    # "8:30\u201310 Uhr": the second may be a full hour (#2950)
    + r"(?:[01]?\d|2[0-4])(?:[:.][0-5]\d)?\s+Uhr\b"
)
_TIME_BEFORE = re.compile(
    r"\b(?:um|ab|gegen|von|bis|zwischen|seit|und)\s+\Z"
    # "ab FRA 10:50" (#3107)
    r"|\b(?:ab|an|von|nach|abflug|ankunft|abfahrt)\s(?-i:[A-Z]{3})\s\Z"
    r"|\b(?:(?-i:HW|NW)|hochwasser|niedrigwasser|sonnenaufgang|sonnenuntergang):?\s\Z",
    re.IGNORECASE,
)


# a letter power after the number: "1/5 m⁶" is left as printed, since "m⁶" after "5 " is
# (`_LETTER_POWER`), after "Fünftel " it is not; a caret power too ("1/3 R^2", #2688)
_LETTER_POWER_AFTER = re.compile(r"\s[^\W\d_](?:[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]|\^[+\u2212({-]?\d)")
# ... and a letter power that ends a unit chain after it ("2/3 m s⁻²", "3/4 kg m²"), if the
# powers rule leaves that power to the units step after the printed number (`_unit_chain`):
# after the fraction's words it would read it (#359)
_CHAIN_POWER_AFTER = re.compile(
    r"\s(?:[^\W\d_]{1,3}[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]*[\s·⋅]+)+(?P<base>[^\W\d_])"
    r"(?:[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]|\^[+\u2212({-]?\d)"
)


def _power_left_after(text: str, end: int) -> bool:
    """True if a letter power after the fraction that ends at `end` is left as printed on
    the first run, where it would be read after the fraction's words on a second run."""
    if _LETTER_POWER_AFTER.match(text, end):
        return not _STATISTICS_SQUARE.match(text, end + 1)  # "1/5 R²": the statistics step's
    chain = _CHAIN_POWER_AFTER.match(text, end)
    return chain is not None and _unit_chain(text, chain.start("base"))


# the last fraction of a range, which has a word itself: "1/2–2/3 der Fälle" (#2757)
_RANGE_TO_FRACTION = re.compile(
    r"(?:\s?[\u2013\u2014]\s?|\sbis\s)(?P<n>\d)/(?P<d>\d\d?)(?![\w/:\u207a\u207b^-]|[.,]\d|\s?\d)"
)


def _range_to_fraction(text: str, end: int) -> bool:
    """True if the fraction that ends at `end` is the first of a range of two fractions."""
    last = _RANGE_TO_FRACTION.match(text, end)
    return (
        last is not None
        and int(last["d"]) in _FRACTION_WORDS
        and 0 < int(last["n"]) < int(last["d"])
    )


_SEASON_BEFORE = re.compile(
    r"(?:[Ss]emester|\b(?:WS|WiSe|Winter|Saison|Spielzeit|Schuljahr|Studienjahr|Haushaltsjahr"
    r"|Gesch\u00e4ftsjahr|Wirtschaftsjahr))[ \u00a0]\Z"
)


_SHEET_BEFORE = re.compile(r"(?<!\w)(?:Bl\.|Blatt)\s\Z")  # "Bl. 3/7" (#3108)
_PAPERS_BEFORE = re.compile(
    r"(?:Dr(?:uck)?s\.|[Dd]rucksache|Verordnung|VO|Richtlinie|RL)(?:\s\((?:EU|EG|EWG)\))?(?:\s(?:Nr\.|Nummer))?\s\Z"
)


def _fractions(text: str, after: _AfterNumber | None = None) -> list[Candidate]:
    found = []
    for match in _FRACTION.finditer(text):
        if _symbol_left(text, match, after):
            continue  # "%.3/4": no number before the "%", which stays a sign on a second run
        if _x_left_alone(text, match.end()) or _power_left_after(text, match.end()):
            continue  # "1/5 m⁶", "2/3 m s⁻²"; "1/5 R²" is read, the statistics step reads "R²"
        n, d = int(match["n"]), int(match["d"])
        if n > d or d == 0:
            continue  # "24/7", "3/2": no reading that is right everywhere
        if _PAPERS_BEFORE.search(text, max(0, match.start() - 28), match.start()):
            continue  # "BR-Drs. 7/18": a paper's number in its term (#2970)
        if _SHEET_BEFORE.search(text, max(0, match.start() - 8), match.start()):
            start, words = match.end("n"), " von "
            reason = f'"{match.group()}" read as "{n}{words}{d}"'
            found.append(Candidate(start, start + 1, words, reason))
            continue
        if d == n + 1 and _SEASON_BEFORE.search(text, max(0, match.start() - 20), match.start()):
            continue  # "Saison 19/20", "im WS 19/20" (#2898)
        if n >= 100 and d == n + 1:
            continue  # "Karl (747/748–814)": two years, one or the other (#2659)
        if d == n + 1 and slash_labels(text, match.start(), "de"):
            start, words = match.end("n"), " und "
            reason = f'two labels "{match.group()}" read as "{n}{words}{d}"'
            found.append(Candidate(start, start + 1, words, reason))
            continue
        pair = pair_unit_de(text, match)
        if pair is not None:
            found += pair
            continue
        if (
            d in _FRACTION_WORDS
            and 0 < n < d
            and (
                not _JOINED_AFTER.match(text, match.end()) or _range_to_fraction(text, match.end())
            )
        ):
            if n == 1:  # "ein halb", "ein Drittel": the voice says "eins" for a lone "1"
                words = f"ein {_FRACTION_WORDS[d]}"
                start = match.start()
            elif d == 2:  # unreachable: 0 < n < 2
                continue
            else:
                words = f" {_FRACTION_WORDS[d]}"
                start = match.end("n")
            reading = f"{n if n > 1 else ''}{words}".strip()
            found.append(
                Candidate(
                    start, match.end(), words, f'fraction "{match.group()}" read as "{reading}"'
                )
            )
            continue
        if _unit_left_alone(text, match.end()):
            continue  # "17/20 g": "20 g" would be the units step's on a second run
        start = match.end("n")
        found.append(
            Candidate(start, start + 1, " von ", f'"{match.group()}" read as "{n} von {d}"')
        )
    return found


def _times(text: str) -> list[Candidate]:
    found = []
    listed = clock_lists(text, "de")
    for match in _TIME.finditer(text):
        in_list = listed.get(match.start("h")) if match["uhr"] is None else None
        if in_list is False:
            continue
        ahead = None if match["uhr"] else _TIME_AHEAD.match(text, match.end())
        if ahead is not None:
            if _unit_left_alone(text, ahead.end()) or _x_left_alone(text, ahead.end()):
                continue  # "9.00 bis 12.30 Uhr N": the second time is left, so the first is too
            words = _time_words(match)
            reason = f'time "{match.group()}" read as "{words}"'
            found.append(Candidate(*match.span(), words, reason))
            after_dash = text[match.end() + 1 : match.end() + 1 + WINDOW]
            second = _TIME.match(after_dash) if ahead["hyphen"] else None
            if second is not None:
                start, end = match.end(), match.end() + 1 + second.end()
                words = f" bis {_time_words(second)}"
                reason = f'time "{text[start:end]}" read as "{words.strip()}"'
                found.append(Candidate(start, end, words, reason))
            continue
        if not (
            in_list
            or match["uhr"]
            or (match.group()[len(match["h"])] == ":" and _time_before(text, match))
        ):
            continue
        if _unit_left_alone(text, match.end()) or _x_left_alone(text, match.end()):
            continue  # "um 13:30 N": read "13 Uhr 30 N", a second run would read "30 N"
        minutes = int(match["m"])
        words = _time_words(match)
        if minutes and _hyphen_range_after(words, text, match.end(), len(str(minutes))):
            continue  # "um 13:30-1500": "13 Uhr 30-1500" would be a range on a second run
        found.append(Candidate(*match.span(), words, f'time "{match.group()}" read as "{words}"'))
    return found


def _time_words(match: re.Match[str]) -> str:
    hours, minutes = int(match["h"]), int(match["m"])
    return f"{hours} Uhr {minutes}" if minutes else f"{hours} Uhr"


def _hyphen_range_after(words: str, text: str, end: int, digits: int) -> bool:
    """True if the number that ends `words`, the reading of what ends at `end`, starts a
    hyphen range `_ranges` reads with what follows (#970). Only a window after `end` is
    looked at, so long blocks stay linear."""
    around = words + text[end : end + WINDOW]
    return _hyphen_range_at(around, len(words) - digits)


# "eine Verd\u00fcnnung von 1:10", "im Verh\u00e4ltnis von 1:20" (#3070)
_OF_A_RATIO = re.compile(
    r"(?i:verd\u00fcnnung(?:en)?|verh\u00e4ltnis(?:sen?)?|mischung(?:en)?|ma\u00dfst(?:ab|\u00e4ben?)"
    r"|quoten?|\u00fcbersetzung|ergebnis|spielstand|score|r\u00fcckstand|ratio|ansatz)\s\Z"
)


def _time_before(text: str, match: re.Match[str]) -> bool:
    """True after "um", "ab", "bis" and the like; not after "bis" or "und" that join it to a
    number before ("1–11:12" reads "1 bis 11:12", and a second run must not see a time)."""
    before = text_before(text, match.start())
    word = _TIME_BEFORE.search(before)
    if word is None or _OF_A_RATIO.search(before, 0, word.start()):
        return False
    joining = word.group().split()[0].lower() in ("bis", "und")
    return not (joining and _DIGIT_BEFORE.search(before, 0, word.start()))


def _slanted_plain(text: str) -> str:
    """`text` with its slanted maths letters plain, same length."""
    if text.isascii():
        return text
    return "".join(
        unicodedata.normalize("NFKC", char) if "\U0001d400" <= char <= "\U0001d7ff" else char
        for char in text
    )


_DAY_BEFORE_YEAR = re.compile(r"(?<![\d.,])\d{1,2}\.\s?\d{1,2}\.\s\Z")


def _ratios(text: str, after: _AfterNumber | None = None) -> list[Candidate]:
    found = []
    # a unit's slanted letter as the plain one a second run finds: "1:1 𝑝M" is "1:1 pM" (#2843)
    letters = _slanted_plain(text)
    for match in _RATIO.finditer(text):
        if _symbol_left(text, match, after):
            continue  # "%.1:2": no number before the "%", which stays a sign on a second run
        # unlike English, "8:64–77" (a volume and its pages) is read as a ratio too: a rule that
        # skipped it before "bis 12.03.2019" would read it on a second run, after the date
        if _unit_left_alone(letters, match.end()) or _x_left_alone(text, match.end()):
            continue  # "3:1 N": "1 N" would be the units step's on a second run
        if standard_year(text, match) or is_duration(text, match.end(), "de"):
            continue
        if len(match["a"]) == 4 and _DAY_BEFORE_YEAR.search(text_before(text, match.start())):
            continue  # "3.4. 1998:1": the year of a date a second run reads (#3052)
        start = match.end("a")
        words = f"{match['a']} zu {match['b'].replace('.', '')}"
        reason = f'ratio "{match.group()}" read as "{words}"'
        if "." in match["b"]:  # a scale: joined, as the thousands rule joins it on a second run
            found.append(Candidate(start, match.end(), words[len(match["a"]) :], reason))
        else:
            found.append(Candidate(start, start + 1, " zu ", reason))
    return found


# --- N-de-9 powers --------------------------------------------------------------------------
_POWER_OF_TEN = re.compile(
    r"(?<![^\WxX])(?<![,^])" + STOP_DE + r"(?P<base>10)(?P<exp>" + SUPER + ")"
)
_SIGNED_POWER = re.compile(
    r"(?<![^\WxX])(?<![,^])"
    + STOP_DE
    + r"(?P<base>\d+)(?P<exp>[⁺⁻]["
    + SUPERSCRIPTS
    + "]+)(?![⁺⁻^])"
)
# "10\u207b\u00b3M", "10^-3M": the letter is read as "Molar" (`formula_amounts`), so the
# power is read too
_BEFORE_MOLAR = re.compile(
    r"(?<![\w,.^])" + STOP_DE + r"(?P<base>10)(?P<exp>\u207b[" + SUPERSCRIPTS + "]{1,2}"
    r"|\^\{?[\u2212-]\d{1,2}\}?)(?=M(?![\w/-]|\.\w))"
)
_CARET = re.compile(
    # after an x glued to a number too, which the units step reads "mal": "1x1^1"
    r"(?:(?<![\w,])|(?<=\d[xX])|(?<=\d [xX]))"
    + STOP_DE
    + r"(?P<base>\d+|[^\W\d_"
    + SUPERSCRIPTS
    + r"])"
    r"(?P<exp>\^(?:\{(?P<braced>[+\u2212-]?\d+)\}|\((?P<paren>[+\u2212-]?\d+)\)|(?P<bare>[+\u2212-]?\d+)))"
    # but an x and a digit, which the units step may read "mal" ("10^2x1"; `_x_left_alone`
    # keeps the power as printed where it does not, #253), and a letter glued on where the
    # units step reads a unit (`unit_glued`); and a "." or "," only with a letter or digit after
    # it ("10^2,5"), not one that ends a sentence or clause ("Nimm x^2, dann", #1354)
    r"(?:(?!(?![xX]\d)[\w⁺⁻]|[.,]\w)|(?P<unit>(?=[^\W\d_])))"
)
_TIMES_TEN = re.compile(r"(?<=\d)\s*[×x]\s*(?P<base>10)(?P<exp>[\u2212-]\d{1,3})(?![\w⁺⁻]|[.,]\d)")
# not after a number and a space ("5 m²", the units step's), but after a time ("24:00 n²",
# which reads "24 Uhr n²", #253)
_LETTER_POWER = re.compile(
    r"(?<![\w/])(?<!(?<!\^)(?<!:\d)\d\s)(?:(?<!,\s)|(?=[^\W\d_]"
    + SUPER
    + r"\s?=(?![=>])))"  # "a = 5, b\u00b2 = 4" (#3114)
    r"(?P<base>[^\W\d_" + SUPERSCRIPTS + r"])(?P<exp>" + SUPER + r")"
    r"(?![\w" + SUPERSCRIPTS + "])"
)
_UNIT_CHAIN = re.compile(
    r"(?<![\w^.,])\d+(?:,\d+)?\s*(?:[^\W\d_"
    + SUPERSCRIPTS
    + r"]{1,3}["
    + SUPERSCRIPTS
    + r"⁺⁻]*[\s·⋅]+)+\Z"
)
# a squared name the statistics step reads ("1 η² x⁶" is "1 Eta-Quadrat x⁶"), not a unit
_STATISTICS_SQUARE = re.compile(r"(?<![^\W\d_])[Rrηωεχ]p?²")


_CLOCK_BEFORE = re.compile(r"(?<![\d:])\d{1,2}:\d\d\s+\Z")


def _unit_chain(plain: str, base: int) -> bool:
    """True if the letter power at `base` is a unit after a number and units ("s⁻¹" in "2 m
    s⁻¹"): the units step's. "x⁶" in "5 m² x⁶" is no unit, nor "η²" a unit before it."""
    if not unit_starts_at(plain, base, "de"):
        return False
    chain = _UNIT_CHAIN.search(text_before(plain, base))
    return chain is not None and not _STATISTICS_SQUARE.search(chain.group())


# not the exponent of a letter ("x^2 x^2"), whose reading ends in a word
_NUMBER_BEFORE = re.compile(r"(?<!\d)(?<![^\W\d_]\^)\d+ \Z")
# not by a space alone, as in English: German has no rule that joins "5 10⁶" (numbers.py N10)
# ("1500–2001⁻⁴" reads "15 hundert bis 2001⁻⁴": a round year read in words joins it too)
_JOINED_BEFORE = re.compile(
    r"(?:\d|\bhundert)\s*(?:[\u2013\u2014\u2012:/-]|\s(?:bis|zu|von)\s)\s*\Z"
)
# "x⁴–1" stays: read "x hoch 4–1", a second run would read "4–1" as a range
_DASH_DIGIT = re.compile(r"\s*[\u2013\u2014\u2012]\s*[\u2212-]?[.,]?\d")


# a caret power the units step leaves after a unit it reads: it reads a whole power "^N" or
# "^{N}" with its unit (#2176), but not one in parentheses, with a plus sign or a leading
# zero, so "2 m^(5)" is "2 Meter" and "^(5)", read "hoch 5" as "10^5" is and English reads
# "to the power of" (#1364)
_UNIT_POWER = re.compile(
    r"\^(?:\{(?P<braced>[+\u2212-]?\d+)\}|\((?P<paren>[+\u2212-]?\d+)\)|(?P<bare>[+\u2212-]?\d+))"
    r"(?![\w⁺⁻^]|[.,]\w)"
)


def unit_powers(
    text: str, plain: str, language: str, words_for: Callable[[str], str]
) -> list[Candidate]:
    """A power printed as the units step does not read it, in parentheses or with a plus sign
    ("2 kg^(5)", "2 kg^+5"), right after a unit it reads (#1364; English, #2248)."""
    found = []
    for unit in readings_of("units", text, language):
        if not text[unit.start : unit.end][-1:].isalpha():
            continue  # "2 %^5", "2 Mio.^5": no unit symbol takes the power
        match = _UNIT_POWER.match(plain, unit.end)
        if match is None:
            continue
        exponent = match["braced"] or match["paren"] or match["bare"]
        printed = text[unit.start : match.end()]
        words = words_for(exponent)
        reason = f'power "{printed}" of a unit read with "{words.strip()}"'
        found.append(Candidate(match.start(), match.end(), words, reason))
    return found


_X_POWER_AHEAD = re.compile(r"\s?[xX](?:[\u207a\u207b\u2070\u00b9\u00b2\u00b3\u2074-\u2079]|\^)")


def _before_an_x(text: str, power: Candidate) -> Candidate:
    """ "x\u2076 x\u2076" as "x hoch sechs x hoch 6": "6 x" would be heard as "6 mal" (#3083)."""
    if power.replacement[-2:] not in _ONE_DIGIT or not _X_POWER_AHEAD.match(text, power.end):
        return power
    words = power.replacement[:-1] + _ONES[int(power.replacement[-1])]
    return replace(power, replacement=words)


_ONE_DIGIT = frozenset(f" {digit}" for digit in range(3, 10))


def _letter_power(exponent: str) -> str | None:
    # only the square has a word, "x Quadrat": German says "x hoch 3" where English says "cubed"
    return " Quadrat" if exponent == "2" else None


def _joined_before(text: str, at: int) -> bool:
    return bool(_JOINED_BEFORE.search(text, max(0, at - WINDOW), at))


def _powers(text: str, plain: str) -> list[Candidate]:
    found: list[tuple[Candidate, int | None]] = []
    molar = {match.end() for match in _BEFORE_MOLAR.finditer(text)}
    for pattern in (_POWER_OF_TEN, _SIGNED_POWER, _TIMES_TEN, _BEFORE_MOLAR):
        for match in pattern.finditer(text):
            words = f" hoch {exponent_words(match['exp'].strip('^{}'))}"
            found.append((_power(text, match, words), match.start("base")))
    for match in bracket_powers(text):
        words = f" hoch {exponent_words(match['exp'])}"
        found.append((_power(text, match, words), None))
    for match in closed_powers(text):
        exponent = exponent_printed(match)
        said = exponent_words(exponent).replace(",", " Komma ")  # as in "x^2,5"
        words = _letter_power(exponent) or f" hoch {said}"
        if text[match.end("exp") : match.end("exp") + 1].isalnum():
            # "x\u00b3m" is "x hoch drei m": "3 m" would be metres on a second run
            words = f" hoch {_ONES[int(exponent)]} " if words[-1:].isdigit() else f"{words} "
        reason = f'power "{match.group()}" read with "{words.strip()}"'
        found.append((Candidate(*match.span("exp"), words, reason), None))
    for match in _CARET.finditer(plain):
        exponent = match["braced"] or match["paren"] or match["bare"]
        if match["unit"] is not None and not unit_glued(plain, match.end(), "de"):
            continue  # "10^2m": the letter may go on the power, so it is left as printed
        letter = match["base"].isalpha()
        if letter and read_with_its_unit(text, match.start("base"), match.end("exp"), "de"):
            # "2 m^2 s^-1": the units step reads the power with its unit, in its compound
            # ("Quadratmeter pro Sekunde"), which "hoch minus 1" here would cut (#2176)
            continue
        before = text_before(plain, match.start("base"))
        # the minutes of a clock time are no number before it, as for a raised power: "um
        # 24:00 R^2" reads "24 Uhr R^2" on a first run, whose "R^2" a second run reads (#970)
        clock = letter and _CLOCK_BEFORE.search(plain, max(0, match.start() - 16), match.start())
        if letter and (
            _unit_chain(plain, match.start("base"))
            or (_NUMBER_BEFORE.search(before) and not clock)
            or unit_read_after_per(plain, match.start("base"), "de")
        ):
            continue  # "5 m^2", "pro m^2": the units step's ("5 Quadratmeter", #230)
        if clock and unit_starts_at(plain, match.start("base"), "de"):
            continue  # "um 13:30 m^2": a unit after a time is left as printed, as the time is
        words = (_letter_power(exponent) if letter else None) or (
            f" hoch {exponent_words(exponent)}"
        )
        found.append((_power(text, match, words), None if letter else match.start("base")))
    caret = {c.start for c, _base in found}
    of_units = unit_powers(text, plain, "de", lambda exponent: f" hoch {exponent_words(exponent)}")
    found += [(c, None) for c in of_units if c.start not in caret]
    for match in _LETTER_POWER.finditer(plain):
        if match["base"] in SQUARED_STATISTICS and match["exp"] == "²":
            continue
        if read_with_its_unit(text, match.start("base"), match.end("exp"), "de"):
            continue  # "3 × 10⁸ m s⁻¹", "5 mmol m⁻² s⁻¹": the units step's (#2577)
        if _unit_chain(plain, match.start("base")) or unit_read_after_per(
            plain, match.start("base"), "de"
        ):
            continue  # "2 m s⁻¹", "pro m³": the units step's (#230)
        if _CLOCK_BEFORE.search(plain, max(0, match.start() - 16), match.start()) and (
            unit_starts_at(plain, match.start("base"), "de")
        ):
            continue  # "um 13:30 m²": a unit after a time is left as printed, as the time is
        exponent = "".join(SUPER_DIGIT.get(c, c) for c in match["exp"])
        words = _letter_power(exponent) or f" hoch {exponent_words(match['exp'])}"
        found.append((_power(text, match, words), None))
    # as in English (numbers.py): a power joined to a number after it, or a number base joined
    # to a number before it, is left as printed
    read_as_ein: set[int] | None = None
    ratio_colons: set[int] | None = None
    kept = []
    for c, base in found:
        joined = _LABEL_JOINED_AFTER.match(text, c.end)
        if joined and _DASH_RANGE.match(text, c.end):
            joined = None  # "10⁴-10⁶": the hyphen is read "bis" in the same run (#1243)
        if joined and text[joined.end() - 1].isdigit():
            # "R³ : 1/5" is "R³ : ein Fünftel" after the first run: no number joins the power
            # there, so it is read on both runs (#970)
            if read_as_ein is None:
                read_as_ein = _read_as_ein(text)
            if joined.end() - 1 in read_as_ein:
                joined = None
        if joined and text[c.end : c.end + 1] == ":":
            # "°C^+5:3" is "°C^+5 zu 3" after a first run that read the ratio, and a second
            # run reads the power before its "zu": so is the first (#2178)
            if ratio_colons is None:
                ratio_colons = {r.start for r in _ratios(text)}
            if c.end in ratio_colons:
                joined = None
        kept.append((_before_an_x(text, c), base, joined))
    return [
        c
        for c, base, joined in kept
        if joined is None
        and not (
            c.replacement[-1:].isdigit()
            and _DASH_DIGIT.match(text, c.end)
            and not _DASH_RANGE.match(text, c.end)
        )
        and (c.replacement.endswith(" ") or c.end in molar or not _unit_left_alone(text, c.end))
        # "× 10-2 x1": "hoch minus 2 x1" would read "mal" on a second run ("x^2 x^2" is read)
        and not (c.replacement[-1:].isdigit() and _x_left_alone(text, c.end))
        and (
            base is None
            or not (_joined_before(text, base) or GLUED_MINUS.match(text, max(0, base - 2), base))
        )
    ]


def _power(text: str, match: re.Match[str], words: str) -> Candidate:
    start, end = match.span("exp")
    printed = text[match.start("base") : end]
    return Candidate(start, end, words, f'power "{printed}" read with "{words.strip()}"')


# --- N-de-10 Roman numerals ------------------------------------------------------------------
_KEYWORDS = frozenset(
    {"kapitel", "teil", "teile", "band", "bände", "phase", "phasen", "typ", "typen", "klasse"}
    | {"klassen", "stufe", "stufen", "studie", "studien", "experiment", "experimente"}
    | {"anhang", "abschnitt", "tabelle", "tabellen", "abbildung", "abbildungen", "weltkrieg"}
    | {"tafel", "tafeln"}
)
_ABBREVIATED_KEYWORDS = frozenset({"abb", "tab", "taf", "kap", "abschn", "bd", "anh"})
# the keywords that number a part of a text: their one numeral is read before a full stop too
# ("Kapitel I. Einleitung" as "Kapitel I, Einleitung" is, #976); after any other keyword
# ("Typ I.", "Phase II.") such a numeral is left as printed, as is "Ludwig XIV.", and so is a
# run ("Teil II und III.")
_PART_KEYWORDS = frozenset(
    {"kapitel", "teil", "teile", "abschnitt", "anhang", "band", "bände"}
    | {"kap", "abschn", "anh", "bd"}
)
# the words that join two numerals of a list; "bzw." is "beziehungsweise" once the
# abbreviations step has read it (#1013)
_LIST_WORDS = r"und|oder|&|sowie|u\.|bzw\.|beziehungsweise"
# a number joined after a Roman numeral or a label's number; unlike `_JOINED_AFTER` not by a
# space, since German has no rule that joins "1 395" (and "Kapitel I 12.03.2019" reads the
# date as words)
_CLOSE_JOINED_AFTER = re.compile(
    r"\s*[\u2013\u2014\u2012:/-]\s*\u2212?[.,]?\d|[.,]?\d|[⁺⁻^⁰¹²³⁴⁵⁶⁷⁸⁹]"
)


@cache
def _roman_run() -> re.Pattern[str]:
    return re.compile(
        r"(?<![\w-])(?P<keyword>[^\W\d_]+)(?P<dot>\.)?(?(dot)\s*|\s+)(?P<run>"
        + ROMAN
        + r"(?:(?:"
        + RUN_SEP
        + r"|,\s*|\s+(?:"
        + _LIST_WORDS
        + r")\s+)"
        + ROMAN
        # with a full stop glued on after it, it is `part_numbers`' ("Kapitel I.2"); before a
        # full stop and white space or the end, only one numeral after a part's keyword is
        # read (`_PART_KEYWORDS`)
        # nor a run cut short before such a numeral: "Teil II und III." is left whole, and so
        # is a range joined by "bis", read none as "Kapitel I. bis III." is (#996, #1010)
        # nor before " %": "Kapitel I %CI" ("1 %CI" would read the CI on a second run)
        # ... but a full stop glued to a sign may stand before the sign's words on a second
        # run ("Kapitel IV.=1" is "Kapitel IV. gleich 1" then): the statistics step decides
        # (#1010), or the units step for its signs ("Kapitel IV.≈1", #1034)
        + r")*)(?![\w⁺⁻%]|\.(?!\s|\Z|"
        + _sign_start()
        + "|"
        + _UNIT_SIGN
        + r")|\s+%|\s+(?:Quadrat|hoch)\b"
        + r"|(?:"
        + RUN_SEP
        + r"|,\s*|\s+(?:"
        + _LIST_WORDS
        + r")\s+)"
        + ROMAN
        + r"|\s+bis\s+"
        + ROMAN
        + r"(?!\w)"
        + ")"
    )


# a list that goes on after a numeral's full stop ("Kapitel I. und II.", "Kapitel I. bis
# III.", "Kapitel I. bzw. II.", "Kapitel I. — II."): the first numeral is no part number on
# its own, so the list stays as printed as a whole, as "Teil II und III." does (#996, #1013)
_LIST_AFTER_STOP = re.compile(
    r"\.(?:,\s*|\s+(?:bis|" + _LIST_WORDS + r")\s+|" + RUN_SEP + r")" + ROMAN + r"(?!\w)"
)


_DASHES = "-\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
# the dashes that are a parenthetical dash even unspaced: the em dash (American prose) and
# the horizontal bar; a hyphen, an en dash or a minus sign is one only with a space on both
# sides (the British and German parenthetical dash), unspaced it is the range dash of both
# languages ("Chapters I–X + Appendix A", "Typ I–V-Kollagen", "Kapitel II–X-Achse" are ranges)
_PARENTHETICAL = "\u2014\u2015"
# a lone letter used as a symbol: a caret ("X^2") or a maths or relation sign ("X = 3", "V ∈ W")
_LETTER_AS_SYMBOL = (
    r"\^|\s*[=\u2248\u2260\u2264\u2265<>+\u2212\u00b1\u00d7\u2208\u2209\u2192\u21a6\u221d]"
)
# a lone letter after a parenthetical dash that is a word, not a range's last numeral: glued
# into a word by a hyphen and a letter ("X-Achse", "X-rays"), used as a symbol, or with a
# possessive ("V's role"; any other apostrophe or closing quote ends a quoted range, "see
# 'Chapters I — V'")
_LETTER_USED = re.compile(r"-[^\W\d_]|['\u2019]s\b|" + _LETTER_AS_SYMBOL)
# a lone letter after a list word or a comma that is a word, not a list's last numeral: glued
# into a word by a hyphen and a letter ("Phase I and X-rays", "Phase I und X-Strahlen": no
# list word joins a range, so a hyphenated word there is never a numeral's compound as "Typ
# I–V-Kollagen" is, #1300), or used as a symbol ("Phase I and X = 3", "Phase I, X^2", #2089);
# a possessive or a copula tells nothing there ("Chapters I and V's themes", "Phases I and V
# are" are lists)
_LETTER_AFTER_A_LIST_WORD = re.compile(r"-[^\W\d_]|" + _LETTER_AS_SYMBOL)
# a lone letter after a parenthetical dash as the subject of a copula or of a verb that
# defines a letter ("X ist hier klein", "V steht für", "X marks it", "V denotes"); a range
# may be followed by any other verb ("Kapitel I — V behandeln", "Chapter I — V covers the
# basics", "Chapter I — V describes the method": a chapter describes, defines or represents as
# naturally as a letter does, so those verbs tell nothing). German needs no such care:
# "Kapitel I–V" takes a plural verb, a letter the singular
_LETTER_PREDICATED = {
    "de": re.compile(
        r"\s+(?:ist|war|sei|steht|bezeichnet|bedeutet|beschreibt|entspricht"
        r"|kennzeichnet|markiert|heißt)\b"
    ),
    "en": re.compile(r"\s+(?:is|was|denotes|stands|marks|means|equals)\b"),
}


def dash_run_read(parts: Sequence[re.Match[str]], text: str, end: int, language: str) -> int:
    """How many of a Roman run's `parts` (its numerals and the dashes and slashes between
    them, as `ROMAN_PART` finds them; `end` is where the run ends in `text`) are read: all
    of them for a range or a list, two fewer where the run's last numeral is a lone I, V or X
    after a dash and a word there, one fewer where it is a lone I, V or X after a list word or
    a comma and glued into a word by a hyphen ("Phase I and X-rays", #1300) or used as a symbol
    ("Phase I and X = 3", #2089), none where a
    dash joins a pair that falls or stays level, which is no range and stays as printed
    whole ("Kapitel III — II"; "3 — 2" would be a digit range on a second run) (#1231).

    Every dash, spaced or not, joins a rising range alike ("Chapters I—V", "Kapitel I – V",
    "I-V", "I―V"): the extracted text keeps the glyph a PDF had, not what the typographer
    meant. A lone letter after a dash is a word where the dash cannot be a range dash (the pair
    falls: "Chapter II — I argue", the pronoun), or where a dash that may be a parenthetical one
    in either language (`_PARENTHETICAL`, or any dash with a space on both sides; an unspaced
    hyphen or en dash is the range dash of both and never parenthetical) is followed by the
    letter used as a symbol or glued into a word ("Phase I — X = 3", "Kapitel II – X-Achse"), by a
    possessive ("Chapter I — V's role"), or by a copula or a defining verb ("Phase I — X marks it",
    "Kapitel II – V steht für"). "Chapter I — V covers the basics" is then a range, as a verb that
    is no predicate of a symbol follows; so are "Section I–X is", "Chapters I–V's themes",
    "Chapter I–X-rays" and "Kapitel II–X-Achse", as on main. The run ends before that dash, and
    the dash and the word stay as printed.
    """
    read = len(parts)
    last, sep = parts[-1], parts[-2]["sep"] if len(parts) >= 3 else None
    if (
        len(parts) >= 2
        and parts[-2]["numeral"]
        and last["numeral"] in ("I", "V", "X")
        and _LETTER_AFTER_A_LIST_WORD.match(text, end)
    ):
        read -= 1  # "Phase I and X-rays", "Phase I and X = 3": the run ends before "and"
    if sep and sep.strip() in _DASHES and last["numeral"] in ("I", "V", "X"):
        falls = roman_value(last["numeral"]) <= roman_value(parts[-3]["numeral"])
        parenthetical = sep.strip() in _PARENTHETICAL or (sep[0].isspace() and sep[-1].isspace())
        if falls or (
            parenthetical
            and (_LETTER_USED.match(text, end) or _LETTER_PREDICATED[language].match(text, end))
        ):
            read -= 2
    previous, after_dash = 0, False
    for part in parts[:read]:
        if part["numeral"]:
            value = roman_value(part["numeral"])
            if after_dash and value <= previous:
                return 0
            previous, after_dash = value, False
        else:
            after_dash = part["sep"].strip() in _DASHES
    return read


def _roman_numerals(plain: str) -> list[Candidate]:
    found = []
    for match in _roman_run().finditer(plain):
        keyword = match["keyword"]
        known = _ABBREVIATED_KEYWORDS if match["dot"] else _KEYWORDS
        if keyword.lower() not in known and (
            match["dot"] or not numbers_things(plain, keyword, match.span("run"), "de")
        ):
            continue
        keyword += match["dot"] or ""
        offset = match.start("run")
        parts = list(ROMAN_PART.finditer(match["run"]))
        if not all(roman_value(p["numeral"]) for p in parts if p["numeral"]):
            continue  # "Typ IIX": not a numeral, so nothing in the run is read as one
        read = dash_run_read(parts, plain, match.end("run"), "de")
        if not read:
            continue  # "Kapitel III — II": no range, so the run is left as printed whole
        parts, stop = parts[:read], offset + parts[read - 1].end()
        run = plain[offset:stop]
        if _CLOSE_JOINED_AFTER.match(plain, stop) or _X_AFTER.match(plain, stop):
            continue  # "Kapitel I-3", "Kapitel I x1": "1-3" a range, "1 x1" "1 mal 1" next time
        glued_after_stop = plain[stop + 1 : stop + 2]
        if plain[stop : stop + 1] == "." and glued_after_stop and not glued_after_stop.isspace():
            sign = first_from(readings_of("statistics", plain, "de"), stop + 1)
            unit = first_from(readings_of("units", plain, "de"), stop + 1)
            if all(r is None or r.start != stop + 1 for r in (sign, unit)):
                continue  # "Kapitel IV.==1": the sign stays as printed, so does the numeral
        if plain[stop : stop + 1] == "." and (
            not (
                match["keyword"].lower() in _PART_KEYWORDS
                or named_by_custom(match["keyword"], "de")
            )
            or len(parts) > 1
            or _LIST_AFTER_STOP.match(plain, stop)
            or _ordinal_on_a_second_run(plain, offset, stop, str(roman_value(run)))
        ):
            continue  # "Typ I.", "Teil II und III.", "Kapitel I. und II.", "Kapitel I. Teil"
        found += roman_candidates(parts, offset, keyword, " und ", " bis ")
    return found


def _ordinal_on_a_second_run(plain: str, start: int, end: int, digits: str) -> bool:
    """True if the numeral at `start`, read as `digits`, makes an ordinal or a date with the
    full stop after it on a second run ("Kapitel I. Teil" is "Kapitel 1. Teil" then, whose
    "1." is "erster"; "Kapitel I. Mai"): it is left as printed there, as before (#976). An
    abbreviated keyword is its words there ("Kap. I. Kapitel" is "Kapitel 1. Kapitel"). Only
    the text around the numeral is looked at, so long blocks stay linear."""
    low = _window_back(plain, start, 2 * WINDOW)
    before = plain[low:start]
    read = _read_before(plain, start)
    if read is not None and read[0] >= low:
        printed = plain[read[0] : start]
        # the reading's words stand apart from the numeral even where none was printed:
        # "Kap.I. Teil" is "Kapitel I. Teil" on a second run, never "KapitelI. Teil" (#1338)
        gap = printed[len(printed.rstrip()) :] or " "
        before = plain[low : read[0]] + read[1] + gap
    around = before + digits + plain[end : _window_ahead(plain, end, 2 * WINDOW)]
    at, stop = len(before), len(before) + len(digits) + 1  # the full stop with it
    return any(c.start < stop and c.end > at for c in (*_ordinals(around), *_dates(around)))


_SECOND_STOP = re.compile(r"(?<=[^\W\d_])\.(?=\.\w)")


def _stops_as_read(text: str, printed: str) -> str:
    """`text` with the full stop of an abbreviation the abbreviations step reads in full put as
    the last letter of its words, where a second full stop and a number follow: "Max..1. Mal"
    is "Maximal.1. Mal" to a second run, so every rule sees a word's full stop there (#2220).
    The text keeps its length; `printed` is the text the abbreviations step reads."""

    def last_letter(match: re.Match[str]) -> str:
        found = read_in_full_to(printed, match.end(), "de")
        if found is None or _LETTER_BUT_X.fullmatch(found.words[-1:]) is None:
            return match.group()
        return found.words[-1]

    return _SECOND_STOP.sub(last_letter, text)


# --- all rules -------------------------------------------------------------------------------


def find_numbers_de(
    text: str,
    *,
    forced: Mapping[tuple[int, int], bool] | None = None,
    spots: dict[tuple[int, int], bool] | None = None,
    editions: bool = False,
    footnote: str | None = None,
) -> list[Candidate]:
    """The German number edits for one block's text, without overlap, in text order.

    `forced` and `spots` are the step's own, for its doubts (`_years`); the readings other
    steps ask for pass neither, so no choice ever reaches them (#1676). Nor do they pass
    `editions`, the document's edition signal, which the step knows (#2094), or `footnote`,
    the word of the job's own footnote hint (`footnote_word`, #2332).

    Rules come most specific first: a date is not also read as ordinals or a range, a label's
    "2.5" not as a decimal.
    """
    # the other rules read the text as a second run sees it after the arrows: "←−1:1" is
    # "←1:1", so its ratio is read on both runs, not left after "−" on the first (#593)
    found_arrows = arrows(text)
    after = _AfterNumber(text)  # the printed text: the statistics step reads its arrows whole
    joined = as_one_arrow(text, found_arrows)
    text = _stops_as_read(joined, after.printed)
    # a number is judged past the citations removed after it, a page pair too where the
    # document cites two editions, wherever its signal stands (D-812, #2094)
    removed = Removed(text, "de", editions=editions)
    plain = fold(text)
    powers = _powers(text, plain)
    worded = _WordedPowers(after, powers)
    labelled, kept = _labelled(text)
    # a range glued to a word's full stop is left whole too, for the citations step (#1807),
    # but not after an abbreviation's: "Max..3-5" is no word and its sources
    kept = sorted(
        kept
        + phone_numbers(text)
        + _file_numbers(text)
        + glued_to_a_word(joined, "de")
        + unsaid_unit_powers(text, "de")
    )
    dates = _dates(text, after)
    rulers = list(rulers_de(plain, ordinal))
    found = pick(
        [
            *numbered_maths(after.printed, "de"),
            *numbered_names(after.printed, "de"),
            *reactions(text, "de"),
            *found_arrows,
            *verse_candidates(text, "de"),
            *decimal_scores(text, "de"),
            *nine_eleven_de(text),
            *function_classes(text, "de"),
            *bracket_ranges(text, "bis"),
            *measure_ranges(text, "de"),
            *formula_amounts(text, "de"),
            *months_of_a_year(text, "de"),
            *typed_powers(text, "de"),
            *fraction_powers(text, "de", "hoch"),
            *mixed_with_units(text, "de"),
            *_whole_prices(text),
            *prices_de(text),
            *francs_before(text),
            *signs_read(text),
            *primes_read(text, "de"),
            *scales_of_ten(text, "de"),
            *running_times(text, "de"),
            *time_signatures(text, "de"),
            *fractions_with_units(text, "de"),
            *fractions_in_compounds(text),
            *per_body_surface(text, "de"),
            *rates_by_area(text, "de"),
            *dash_minuses(text),
            *list_dots(text, "de"),
            *lab_amounts(text, "de"),
            *paired_amounts(text, "de"),
            *part_numbers(text, "de"),
            *amounts_before_de(text),
            *amounts_of_a_day(text, "de"),
            *paragraphs_of_a_statute(text),
            *parts_of_a_sentence(text),
            *_other_editions(text),
            *bearings_de(text),
            *_quarters(text),
            *e_numbers(text, "de", "mal", "hoch", "bis"),
            *dates,
            *_edition_ordinals(text),
            *_days_after_months(text),
            *_ordinal_lists(text, footnote),
            *_ordinals(text, after, footnote),
            *_roman_numerals(plain),
            *rulers,
            *amounts_de(text, _ordinals),
            *labelled,
            *powers,
            *_times(text),
            *_decimals(text, after),
            *_thousands(text, worded, after, removed),
            *_years(text, worded, forced, spots, after, removed),
            *_ranges(text, worded, after),
            *_ratios(text, after),
            *_fractions(text, after),
        ]
    )
    # a label's run left as printed ("Abschnitt 2.5 und 2.612-1") is left whole: "2612" read
    # alone would make "2.5" a label's number on a second run
    found = _outside(found, kept)
    # an arrow read after a date comes first: it is the whole arrow, "=⇒" too, where the
    # arrows rule would only join its pieces
    return pick(
        [
            *_arrows_read_after_dates(text, after, found, [*dates, *rulers]),
            *found,
            *tildes_read_after(after.printed, found, "de"),
        ]
    )


def _arrows_read_after_dates(
    text: str, after: _AfterNumber, found: Sequence[Candidate], dates: Sequence[Candidate]
) -> list[Candidate]:
    """The statistics step's reading of an arrow of logic after a date without its year that
    this step reads in words, where the statistics step leaves it after the date's full stop:
    a second run reads it after the month ("am 3.4. ⇒ Mai" is "am dritten April daraus folgt
    Mai", as "am 3. April ⇒ Mai" is), so this run does too, with the statistics step's words
    (#1383). A ruler's number read in words is one such, too ("Ludwig XIV.=⇒1", #3055).
    A named arrow ("am 3.4. ⇒ bezeichnet") is left after the month too. Borrowing the
    statistics step's words is bound by "A step that proposes another step's reading" in
    `readings.py`."""
    read_dates = set(dates)
    arrows = []
    for c in found:
        if c not in read_dates or text[c.end - 1 : c.end] != ".":
            continue  # with its year ("3.4.2026 ⇒") the statistics step reads the arrow
        if not after.unread_arrow(text, c.end):
            continue
        read = after.arrow_read_after(c.replacement.split()[-1], c.end)
        if read is None:
            continue
        start, end, words = read
        printed = after.printed[start:end]
        reason = f'arrow "{printed}" after a number read in words read as "{words}"'
        arrows.append(Candidate(start, end, words, reason))
    return arrows


# a "~" or "∼" after a number, spaced or glued
_TILDE_AFTER = re.compile(r"[ \u00a0]{0,2}(?P<tilde>[~\u223c])")


def tildes_read_after(printed: str, found: Sequence[Candidate], language: str) -> list[Candidate]:
    """The units step's reading of a "~" after a number this step reads in words, where the
    units step leaves it after the printed digits ("5~10" stays): a second run sees the words
    before it and reads it ("1/2 ~ 2" is "1 half about 2", "ein halb etwa 2"), so this run does
    too, with the units step's words (#1083, #1234). Only a window after each reading is
    looked at, so long blocks stay linear. Borrowing the units step's words is bound by "A step
    that proposes another step's reading" in `readings.py`."""
    tildes = []
    units: Sequence[Reading] | None = None
    for c in found:
        tilde = _TILDE_AFTER.match(printed, c.end)
        if tilde is None or not c.replacement[-1:].isalpha():
            continue
        at = tilde.start("tilde")
        if units is None:
            units = readings_of("units", printed, language)
        if holding(units, at) is not None:
            continue  # read by the units step already
        around = c.replacement + printed[c.end : c.end + WINDOW]
        shifted = len(c.replacement) + at - c.end
        read = holding(readings_of("units", around, language), shifted)
        if read is None or (read.start, read.end) != (shifted, shifted + 1):
            continue
        said = read.words.strip()
        reason = f'"{printed[at]}" after a number read in words read as "{said}"'
        tildes.append(Candidate(at, at + 1, read.words, reason))
    return tildes


# a court's file number ("VI ZR 8/14", "1 BvR 209/83", "Az. 3-10 O 86/12"): a chamber
# number (Roman or Arabic), a register of one to five letters and number/year; or after "Az."
# or "Aktenzeichen" its first token with a digit. No fraction, range or ratio is read there,
# and a dash before one is no range ("15.12.1983 – 1 BvR 209/83").
_FILE_SHAPE = FILE_NUMBER_DE
_FILE_NUMBER = re.compile(_FILE_SHAPE)
_FILE_LABEL = re.compile(
    r"\b(?:Az\.|Aktenzeichen)(?:\s+lautet)?\s*:?\s*(?P<token>[^\s;,()]*\d[^\s;,()]*?)"
    r"(?=[.:]?(?:[\s;,()]|\Z))"
)
# "Inv.-Nr. 12-345": a museum's or an owner's number for one thing (#3026)
_INVENTORY = re.compile(r"\b(?:Inv\.-Nr\.|Inventarnummer)\s?(?P<token>\d+-\d+)(?![\w-])")
_FILE_AFTER = re.compile(r"\s*" + _FILE_SHAPE)


def _file_numbers(text: str) -> list[tuple[int, int]]:
    """The spans of the court file numbers in a text."""
    shaped = [match.span() for match in _FILE_NUMBER.finditer(text)]
    starts = {start for start, _ in shaped}
    # after "Az." a number of another shape is kept by its first token ("Az. 12/2019")
    labelled = [
        match.span("token")
        for match in _FILE_LABEL.finditer(text)
        if match.start("token") not in starts
    ]
    owned = [match.span("token") for match in _INVENTORY.finditer(text)]
    return sorted(shaped + labelled + owned)


def _outside(found: list[Candidate], kept: list[tuple[int, int]]) -> list[Candidate]:
    """The candidates (in text order) not inside a kept span (sorted by start)."""
    result, k = [], 0
    for candidate in found:
        while k < len(kept) and kept[k][1] <= candidate.start:
            k += 1
        if k < len(kept) and kept[k][0] <= candidate.start and candidate.end <= kept[k][1]:
            continue
        result.append(candidate)
    return result
