"""The word lists the abbreviation and unit steps read, kept as data (TP-08, D-229).

One folder per language under `textprep/data/` (`en/abbreviations.toml`, `en/units.toml`;
German also `de/sentence_openers.toml`, #227; `clause_openers.toml`, #460; the acronyms
step's pronunciation list `acronyms.toml`, #1704),
written for sci2audio. A list is read once and checked as it is read: a missing field, a
wrong type or a form listed twice raises `ValueError` naming the file and the entry, so a
broken list fails the first test that loads it, never a job. A language without a folder
has no list (`None`).
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from functools import cache
from importlib.resources import files
from typing import Any

BEFORE = (
    "anything",
    "number",
    "label",
    "word",
    "date",
    "law",
)  # where an abbreviation is read in full
GENDERS = ("m", "f", "n")  # a unit's grammatical gender, for "ein"/"eine" before it (German)
CASES = ("nominative", "dative", "accusative")  # the forms of "ein" a list may give


@dataclass(frozen=True)
class Abbreviation:
    """One abbreviation: its printed forms and what is read instead."""

    printed: tuple[str, ...]
    reads: str
    before: str  # one of BEFORE
    can_end_sentence: bool = False
    exact_case: bool = False  # found only as printed, read as listed ("S." Seite, "s." siehe)
    before_year: str = ""  # read instead before a year: "u. a. (2019)" is "und andere"
    after_page: bool = False  # read only after a page number: "S. 12 f." (#231, D-646)
    after_number: bool = False  # read only after a number: "20 v. H." (#2692)
    after_paragraph: str = ""  # read instead after "Abs. 1": "Abs. 1 S. 2" is "Satz" (#264)
    after_sentence: bool = False  # read only after a sentence's number: "S. 1 Hs. 2" (#264)
    inside_citation: bool = False  # no sentence end before "BDSG", "§", "Abs." (#264)
    declined: bool = False  # an adjective, its ending set by the words around it (#2665)
    # keeps its full stop at the block's end and before a sentence opener only, as a capital
    # after it may be its own noun: "5 Pers. Danach", "5 Stk. Eier" (#2876)
    ends_before_opener: bool = False


@dataclass(frozen=True)
class Unit:
    """One unit: its printed forms and its singular and plural readings."""

    printed: tuple[str, ...]
    singular: str
    plural: str
    length: bool = False  # a power 2 or 3 reads "square" / "cubic" before it
    per_only: bool = False  # a word read as a unit only after "per": "day" in "kg⁻¹ day⁻¹"
    not_before_word: bool = False  # also an English word: "1 A note" is not "1 ampere note"
    gender: str = ""  # "m", "f" or "n" where the language says "1" by gender ("eine Sekunde")
    # a power 2 after "per" is joined as a square, as a length's is: German "pro Quadratsekunde"
    # for "s⁻²" (#250, D-646); needs `joined_powers`
    square_after_per: bool = False
    # a number word before what it counts, which takes the number's plural and leaves the unit
    # after it a plural of its own: "5 Mrd. €" is "5 Milliarden Euro", "1 Mio. t" "eine
    # Million Tonnen" (#2654)
    magnitude: bool = False


@dataclass(frozen=True)
class UnitList:
    """Everything the unit step reads: units, magnitude letters and its own words."""

    units: tuple[Unit, ...]
    magnitudes: dict[str, str]  # printed letter -> word ("K" -> "thousand")
    words: dict[str, str]  # per, square, cubic, squared, cubed, approximately, about, times
    labels: frozenset[str]  # words before a number that make it a label, lower case
    articles: frozenset[str]  # "a", "an"; may be empty
    decimal: str = "."  # the decimal sign numbers are printed with ("," in German)
    joined_powers: bool = False  # "square"/"cubic" written into the unit: "Quadratmeter"
    hyphen_singular: bool = True  # "a 5-km race": singular when joined by a hyphen
    # the words read for "1" before a unit, by case and gender ({"nominative": {"f": "eine"}})
    ones: dict[str, dict[str, str]] = field(default_factory=dict)
    dative: frozenset[str] = frozenset()  # words before "1" that ask for the dative
    accusative: frozenset[str] = frozenset()  # words before "1" that ask for the accusative
    # words that join labels in a list besides ",", "&", a dash, "and" and "or" ("bzw.")
    label_joins: tuple[str, ...] = ()


@dataclass(frozen=True)
class AcronymList:
    """How the acronyms step pronounces a short form (#1704): never what it means."""

    said: dict[str, str]  # printed -> the spelling the voice says as a word ("BERT": "Bert")
    spelled: frozenset[str]  # said as an ordinary word by the voice, so spelled where defined


_WORDS = ("per", "square", "cubic", "squared", "cubed", "approximately", "about", "times")
# optional keys of [words] for languages that print and say numbers otherwise (German)
_LANGUAGE_KEYS = (
    "labels", "articles", "decimal", "joined_powers", "hyphen_singular", "one", "dative",
    "accusative", "label_joins",
)  # fmt: skip


def _language(language: str) -> str:
    return language.split("-", 1)[0].lower()


def region_of(language: str) -> str:
    """The region subtag of a BCP 47 tag in upper case ("en-US", "en-Latn-US": "US"), or ""
    for a tag with none ("en", "en-Latn")."""
    for subtag in language.split("-")[1:]:
        if _REGION.fullmatch(subtag):
            return subtag.upper()
        if not (subtag.isascii() and subtag.isalpha() and len(subtag) in (3, 4)):
            return ""  # past the extended language and script subtags, no region follows
    return ""


_REGION = re.compile(r"[A-Za-z]{2}|[0-9]{3}")


def _source(language: str, name: str) -> tuple[str, str] | None:
    """The file's name for messages and its text, or None if the language has none."""
    folder = _language(language)
    path = files("sci2audio.textprep").joinpath("data", folder, name)
    if not path.is_file():
        return None
    return f"textprep/data/{folder}/{name}", path.read_text(encoding="utf-8")


def _load(where: str, text: str) -> dict[str, Any]:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"{where}: {error}") from None


def _strings(where: str, entry: dict[str, Any], key: str) -> tuple[str, ...]:
    value = entry.get(key)
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(item, str) and item.strip() == item and item for item in value)
    ):
        raise ValueError(f"{where}: {key} must be a list of printed forms, got {value!r}")
    return tuple(value)


def _text(where: str, entry: dict[str, Any], key: str) -> str:
    value = entry.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where}: {key} must be words, got {value!r}")
    return value


def _flag(where: str, entry: dict[str, Any], key: str) -> bool:
    value = entry.get(key, False)
    if not isinstance(value, bool):
        raise ValueError(f"{where}: {key} must be true or false, got {value!r}")
    return value


def _no_extra(where: str, entry: dict[str, Any], keys: set[str]) -> None:
    if extra := set(entry) - keys:
        raise ValueError(f"{where}: unknown keys {sorted(extra)}")


def _once(where: str, forms: list[str]) -> None:
    seen: set[str] = set()
    for form in forms:
        if form in seen:
            raise ValueError(f"{where}: {form!r} is listed twice")
        seen.add(form)


@cache
def abbreviations(language: str) -> tuple[Abbreviation, ...] | None:
    """The abbreviations read in full for a language ("en-GB" uses "en"), or None."""
    source = _source(language, "abbreviations.toml")
    return None if source is None else parse_abbreviations(*source)


@cache
def units(language: str) -> UnitList | None:
    """The units, magnitude letters and words of the unit step for a language, or None. A
    unit's names are those the list gives for the tag's region where it gives any ("en-US"
    reads "meter"), else its own ("en", "en-GB" read "metre", #114)."""
    source = _source(language, "units.toml")
    return None if source is None else parse_units(*source, region=region_of(language))


@cache
def sentence_openers(language: str) -> frozenset[str]:
    """The words that start a sentence after a number or a unit printed with a full stop
    ("3. Die Studie", "2 Std. Danach"), as printed; empty for a language without a list."""
    source = _source(language, "sentence_openers.toml")
    return frozenset() if source is None else parse_sentence_openers(*source)


@cache
def clause_openers(language: str) -> frozenset[str]:
    """The words that open a new clause after a comma ("…, but", "…, dass"), lower case; a
    long sentence is cut best before one of them (#460). Empty for a language without a list."""
    source = _source(language, "clause_openers.toml")
    return frozenset() if source is None else parse_clause_openers(*source)


@cache
def acronym_list(language: str) -> AcronymList:
    """The acronyms step's pronunciation list for a language ("en-GB" uses "en"); empty for a
    language without one."""
    source = _source(language, "acronyms.toml")
    return AcronymList({}, frozenset()) if source is None else parse_acronyms(*source)


def parse_acronyms(where: str, text: str) -> AcronymList:
    """Read and check a pronunciation list: a [said] table of short forms and the one word
    each is said as, and a [spelled] list of short forms; none listed twice."""
    data = _load(where, text)
    _no_extra(where, data, {"said", "spelled"})
    said_table = data.get("said", {})
    if not isinstance(said_table, dict):
        raise ValueError(f"{where}: said must be a table, got {said_table!r}")
    spelled_table = data.get("spelled", {})
    if not isinstance(spelled_table, dict):
        raise ValueError(f"{where}: spelled must be a table, got {spelled_table!r}")
    _no_extra(f"{where}, spelled", spelled_table, {"forms"})
    spelled = _strings(f"{where}, spelled", spelled_table, "forms") if spelled_table else ()
    said: dict[str, str] = {}
    for short, word in said_table.items():
        at = f"{where}, said {short}"
        if not isinstance(word, str) or not word.isalpha() or word.isupper():
            raise ValueError(
                f"{at}: give the one word it is said as, not in capitals, got {word!r}"
            )
        said[short] = word
    for short in [*said, *spelled]:
        if not (short.isalpha() and short.isupper() and 2 <= len(short) <= 10):
            raise ValueError(f"{where}: {short!r} is not two to ten capital letters")
    _once(where, [*said, *spelled])
    return AcronymList(said, frozenset(spelled))


# white space, maybe an opening quote or bracket, then a word that is not the first part of
# a compound ("Der 2. In-vitro-Versuch" is no "In", #267)
_NEXT_WORD = re.compile(r"\s+[\"'(\[\u201c\u2018\u201e\u00bb]?([^\W\d_]+)\b(?![-\u2010\u2011])")
# German: the low single quote too, which opens a German sentence as „ does (#1314)
_NEXT_WORD_DE = re.compile(
    r"\s+[\"'(\[\u201c\u2018\u201e\u201a\u00bb]?([^\W\d_]+)\b(?![-\u2010\u2011])"
)


def opens_sentence(text: str, position: int, language: str) -> bool:
    """True if a word of the language's sentence-opener list follows `position` after white
    space (and maybe an opening quote or bracket): "2 Std. Danach", "3. „Die"."""
    openers = sentence_openers(language)
    german = language.split("-", 1)[0].lower() == "de"
    found = (_NEXT_WORD_DE if german else _NEXT_WORD).match(text, position) if openers else None
    return found is not None and found.group(1) in openers


def parse_sentence_openers(where: str, text: str) -> frozenset[str]:
    """Read and check a sentence-opener list: one capitalised word each, none twice."""
    data = _load(where, text)
    _no_extra(where, data, {"openers"})
    words = _strings(where, data, "openers")
    for word in words:
        if not (word.isalpha() and word[0].isupper()):
            raise ValueError(f"{where}: {word!r} is not one capitalised word")
    _once(where, list(words))
    return frozenset(words)


def parse_clause_openers(where: str, text: str) -> frozenset[str]:
    """Read and check a clause-opener list: one lower-case word each, none twice."""
    data = _load(where, text)
    _no_extra(where, data, {"openers"})
    words = _strings(where, data, "openers")
    for word in words:
        if not (word.isalpha() and word.islower()):
            raise ValueError(f"{where}: {word!r} is not one lower-case word")
    _once(where, list(words))
    return frozenset(words)


def parse_abbreviations(where: str, text: str) -> tuple[Abbreviation, ...]:
    """Read and check an abbreviation list; `where` names it in error messages."""
    data = _load(where, text)
    _no_extra(where, data, {"abbreviation"})
    result = []
    for number, entry in enumerate(data.get("abbreviation", []), 1):
        at = f"{where}, abbreviation {number}"
        _no_extra(
            at,
            entry,
            {
                "printed",
                "reads",
                "before",
                "can_end_sentence",
                "exact_case",
                "before_year",
                "after_page",
                "after_number",
                "ends_before_opener",
                "after_paragraph",
                "after_sentence",
                "inside_citation",
                "declined",
            },
        )
        printed = _strings(at, entry, "printed")
        if not all(form.endswith(".") for form in printed):
            raise ValueError(f"{at}: every printed form ends in a full stop, got {printed!r}")
        before = entry.get("before")
        if before not in BEFORE:
            raise ValueError(f"{at}: before must be one of {BEFORE}, got {before!r}")
        before_year = _text(at, entry, "before_year") if "before_year" in entry else ""
        after_paragraph = _text(at, entry, "after_paragraph") if "after_paragraph" in entry else ""
        result.append(
            Abbreviation(
                printed,
                _text(at, entry, "reads"),
                before,
                _flag(at, entry, "can_end_sentence"),
                _flag(at, entry, "exact_case"),
                before_year,
                _flag(at, entry, "after_page"),
                _flag(at, entry, "after_number"),
                after_paragraph,
                _flag(at, entry, "after_sentence"),
                _flag(at, entry, "inside_citation"),
                _flag(at, entry, "declined"),
                ends_before_opener=_flag(at, entry, "ends_before_opener"),
            )
        )
    # a form found in any case may not share its letters with another form; forms found only
    # as printed ("S." and "s.") may, if they differ as printed
    _once(
        where,
        [form.casefold() for entry in result if not entry.exact_case for form in entry.printed],
    )
    _once(where, [form for entry in result if entry.exact_case for form in entry.printed])
    loose = {form.casefold() for entry in result if not entry.exact_case for form in entry.printed}
    for entry in result:
        for form in entry.printed if entry.exact_case else ():
            if form.casefold() in loose:
                raise ValueError(f"{where}: {form!r} is also listed in any case")
    return tuple(result)


def parse_units(where: str, text: str, region: str = "") -> UnitList:
    """Read and check a unit list; `where` names it in error messages. A unit read with
    `region` takes the names its `region` table gives for it, if any."""
    data = _load(where, text)
    _no_extra(where, data, {"words", "magnitude", "unit"})
    words_entry = data.get("words")
    if not isinstance(words_entry, dict):
        raise ValueError(f"{where}: a [words] table is needed")
    at_words = f"{where}, words"
    _no_extra(at_words, words_entry, {*_WORDS, *_LANGUAGE_KEYS})
    words = {key: _text(at_words, words_entry, key) for key in _WORDS}
    labels = frozenset(w.lower() for w in _strings(at_words, words_entry, "labels"))
    articles = frozenset(
        w.lower()
        for w in (_strings(at_words, words_entry, "articles") if "articles" in words_entry else ())
    )
    decimal = words_entry.get("decimal", ".")
    if decimal not in (".", ","):
        raise ValueError(f'{at_words}: decimal must be "." or ",", got {decimal!r}')
    ones = _ones(at_words, words_entry.get("one", {}))
    dative = frozenset(
        w.lower()
        for w in (_strings(at_words, words_entry, "dative") if "dative" in words_entry else ())
    )
    accusative = frozenset(
        w.lower()
        for w in (
            _strings(at_words, words_entry, "accusative") if "accusative" in words_entry else ()
        )
    )
    if (dative or accusative) and not ones:
        raise ValueError(f"{at_words}: dative and accusative words need a [words.one] table")
    magnitudes: dict[str, str] = {}
    for number, entry in enumerate(data.get("magnitude", []), 1):
        at = f"{where}, magnitude {number}"
        _no_extra(at, entry, {"printed", "reads"})
        reads = _text(at, entry, "reads")
        for form in _strings(at, entry, "printed"):
            if form in magnitudes:
                raise ValueError(f"{at}: {form!r} is listed twice")
            magnitudes[form] = reads
    result = []
    for number, entry in enumerate(data.get("unit", []), 1):
        at = f"{where}, unit {number}"
        _no_extra(
            at,
            entry,
            {
                "printed",
                "singular",
                "plural",
                "length",
                "per_only",
                "not_before_word",
                "gender",
                "square_after_per",
                "magnitude",
                "region",
            },
        )
        names = _regions(at, entry.get("region", {})).get(
            region, (_text(at, entry, "singular"), _text(at, entry, "plural"))
        )
        gender = entry.get("gender", "")
        if gender not in ("", *GENDERS):
            raise ValueError(f"{at}: gender must be one of {GENDERS}, got {gender!r}")
        if ones and not gender:
            raise ValueError(f"{at}: the list reads 1 by gender, so every unit needs a gender")
        result.append(
            Unit(
                _strings(at, entry, "printed"),
                *names,
                _flag(at, entry, "length"),
                _flag(at, entry, "per_only"),
                _flag(at, entry, "not_before_word"),
                gender,
                _flag(at, entry, "square_after_per"),
                _flag(at, entry, "magnitude"),
            )
        )
    _once(where, [form for unit in result for form in unit.printed])
    return UnitList(
        tuple(result),
        magnitudes,
        words,
        labels,
        articles,
        decimal,
        _flag(at_words, words_entry, "joined_powers"),
        _flag(at_words, words_entry, "hyphen_singular")
        if "hyphen_singular" in words_entry
        else True,
        ones,
        dative,
        accusative,
        tuple(
            w.lower()
            for w in (
                _strings(at_words, words_entry, "label_joins")
                if "label_joins" in words_entry
                else ()
            )
        ),
    )


def _regions(where: str, table: Any) -> dict[str, tuple[str, str]]:
    """A unit's [region] table: for each region subtag, its singular and plural names there."""
    if not isinstance(table, dict):
        raise ValueError(f"{where}: region must be a table of regions, got {table!r}")
    names = {}
    for name, given in table.items():
        at = f"{where}, region {name}"
        if not (_REGION.fullmatch(name) and name == name.upper()):
            raise ValueError(f"{at}: a region is a region subtag in upper case, as US or 419")
        if not isinstance(given, dict) or set(given) != {"singular", "plural"}:
            raise ValueError(f"{at}: give exactly singular and plural, got {given!r}")
        names[name] = (_text(at, given, "singular"), _text(at, given, "plural"))
    return names


def _ones(where: str, table: Any) -> dict[str, dict[str, str]]:
    """The [words.one] table: for each case, the word for "1" before a unit of each gender."""
    if not isinstance(table, dict):
        raise ValueError(f"{where}: one must be a table of cases, got {table!r}")
    _no_extra(f"{where}, one", table, set(CASES))
    if table and "nominative" not in table:
        raise ValueError(f"{where}, one: the nominative is needed")
    ones = {}
    for case, forms in table.items():
        at = f"{where}, one, {case}"
        if not isinstance(forms, dict) or set(forms) != set(GENDERS):
            raise ValueError(f"{at}: give exactly the genders {GENDERS}, got {forms!r}")
        ones[case] = {gender: _text(at, forms, gender) for gender in GENDERS}
    return ones
