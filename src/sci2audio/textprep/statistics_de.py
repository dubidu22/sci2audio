# ruff: noqa: RUF001, RUF003
# (minus signs, primes and Greek letters are what these rules are about)
"""German statistics read as words (TP-11, #130): the statistics step's German rules.

The German voice's front end says nothing for "<" and ">", drops the bracket of "t(34)" and
spells "KI" (plans/v11-german-measure-misaki.txt). These rules mirror the English ones in
statistics.py, which also reads the comparison signs with `OPERATORS_DE`:

- S-de-1 (D-177): comparison signs read as words ("p kleiner als 0 Komma 0 5").
- S-de-2 (D-477): a df bracket read "mit ... Freiheitsgraden" ("t mit 34 Freiheitsgraden",
  "F mit 2 und 57 Freiheitsgraden", "Chi-Quadrat mit 1 Freiheitsgrad").
- S-de-3: R², η², ηp², ω², ε² read "Quadrat" and χ² "Chi-Quadrat".
- S-de-4: "KI" and "CI" read "Konfidenzintervall"; the bracketed pair after it "1 Komma 2 bis 3
  Komma 4". German pairs are split by ";" or a comma and a space, since a comma alone is the
  decimal sign ("[1,2; 3,4]").
- S-de-5: "OR" before a comparison sign read "Odds Ratio".
- S-de-6 (#796): "⇒", "⇐" and "⇔" between two operands read "daraus folgt", "folgt aus" and
  "genau dann, wenn"; so are "=>" and "<=>".

The numbers inside a df bracket or an interval are read here, as German says them, since the
edit covers them; every other number is the numbers step's (numbers_de.py).
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Iterator, Mapping, Sequence
from types import MappingProxyType

from sci2audio.textprep.acronyms import defines_short_form
from sci2audio.textprep.dropped_signs import dropped_signs
from sci2audio.textprep.notation import (
    BEFORE_CI_THING,
    DF_OF_A_LOST_INDEX,
    MAX_JOINED_INTERVALS,
    OVER_DE,
    TEST_STATISTIC,
    THEN_OPERATOR,
    WINDOW,
    Candidate,
    SilentMarks,
    empty_sets,
    odds_ratios,
    padded,
    silent_marks,
    squared,
    unit_follows,
)
from sci2audio.textprep.readings import Unread, Words, unread_in

OPERATORS_DE = {
    "=": "gleich",
    "<": "kleiner als",
    ">": "größer als",
    "≤": "kleiner oder gleich",
    "⩽": "kleiner oder gleich",
    "≦": "kleiner oder gleich",
    "≥": "größer oder gleich",
    "⩾": "größer oder gleich",
    "≧": "größer oder gleich",
    "≠": "ungleich",
    ">=": "größer oder gleich",
    "<=": "kleiner oder gleich",
    "!=": "ungleich",
    "==": "gleich",
    "̸=": "ungleich",
    "≠": "ungleich",
    "±": "plus minus",
    "∓": "minus plus",
    "≪": "viel kleiner als",
    "≫": "viel größer als",
    # sets and logic, on which both voices are silent (#2698)
    "∈": "Element von",
    "∉": "nicht Element von",
    "⊂": "Teilmenge von",
    "⊆": "Teilmenge von oder gleich",
    "⊃": "Obermenge von",
    "⊇": "Obermenge von oder gleich",
    "⊄": "nicht Teilmenge von",
    "⊈": "nicht Teilmenge von oder gleich",
    "⊊": "echte Teilmenge von",
    "⊋": "echte Obermenge von",
    "∋": "enthält",
    "∌": "enthält nicht",
    "≢": "nicht identisch mit",
    "≉": "nicht ungefähr gleich",
    "≰": "nicht kleiner oder gleich",
    "≱": "nicht größer oder gleich",
    "≮": "nicht kleiner als",
    "≯": "nicht größer als",
    "∪": "vereinigt mit",
    "∩": "geschnitten mit",
    "∀": "für alle",
    "∃": "es gibt",
    "∄": "es gibt kein",
    "∇": "Nabla",
}

# S-de-6 (#796): the arrows of logic between two operands, which the voice does not read
ARROWS_DE = {"⇒": "daraus folgt", "⇐": "folgt aus", "⇔": "genau dann, wenn"}
# ... but a derivation step of a grammar where the document names a derivation (#845): "S ⇒
# NP VP" ergibt, "α ∗⇒ β" ergibt in mehreren Schritten
DERIVES_DE = {"⇒": "ergibt", "∗⇒": "ergibt in mehreren Schritten"}
# what names a derivation: "Ableitung" in any word and any case ("Ableitungsschritt",
# "Linksableitung", "ABLEITUNGEN"); also a derivative or a heat sink ("Wärmeableitung"), a
# limit of the signal
DERIVATION_DE = re.compile("ableitung", re.IGNORECASE)
# ... unless the text names the arrow (#867): after a word that introduces a symbol ("wobei
# ⇒", "Wir schreiben ⇒", "Hier sei ⇒", "Er bezeichnet ⇒", #1411) or a noun naming it ("Der
# Pfeil ⇒", "Die Relation ⇒ gilt", #1411) or before a verb that says what it stands for ("⇒
# bezeichnet", "⇒ steht für"). Lowercase
NAMED_BEFORE_DE = frozenset(
    {"wobei", "wo", "hier", "sei", "seien", "schreiben", "schreibt", "schreibe", "bezeichnet",
     "bezeichnen", "bezeichne", "pfeil", "pfeile", "pfeils", "symbol", "symbole", "symbols",
     "zeichen", "relation", "relationen", "operator", "operatoren", "operators", "mit",
     "verwenden", "verwendet", "benutzen", "benutzt"}
)  # fmt: skip
# an article before the arrow makes it a noun only before a capital ("das ⇒ Symbol"); before
# a lowercase word it is a pronoun ending a clause ("Es regnet, das ⇒ nasse Straßen.")
ARTICLES_DE = frozenset(
    {"der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "eines"}
)
NAMED_AFTER_DE = frozenset(
    {"bezeichnet", "bezeichnen", "markiert", "markieren", "steht", "stehen", "bedeutet",
     "bedeuten", "ist", "meint", "kennzeichnet"}
)  # fmt: skip

# a German number: a decimal comma or point, or a thousands point ("1.234")
_NUMBER = r"\d+(?:[.,]\d+)*"
# two numbers in a bracket are parted by ";" or by a comma and a space: "F(2, 57)"; "t(34,5)"
# is one number
_PAIR = r"(?:\s*;\s*|,\s+)"

# S-de-2: a test statistic, its df in a bracket, then a comparison sign
_DF_BRACKET = (
    r"(?P<paren>\(\s*(?P<a>" + _NUMBER + r")\s*"
    r"(?:" + _PAIR + r"(?:(?P<n>[Nn]\s*=\s*\d[\d.]*)|(?P<b>" + _NUMBER + r")))?\s*\))"
)
_DF = re.compile(TEST_STATISTIC + _DF_BRACKET + THEN_OPERATOR)
_DF_WORD = "mit"  # its df read after this
# ... and set apart by a space, only before "=", as in English (#1120)
_DF_SPACED = re.compile(TEST_STATISTIC + r"(?P<gap> )" + _DF_BRACKET + r"(?=\s*=)")

# S-de-3
_SQUARED_NAMES = {
    "R": "R Quadrat",
    "r": "r Quadrat",
    "η": "Eta-Quadrat",
    "ω": "Omega-Quadrat",
    "ε": "Epsilon-Quadrat",
    "χ": "Chi-Quadrat",
}
_PARTIAL = "partielles "  # before "Eta-Quadrat" only
_CI_WORDS = ("Konfidenzintervall", "Konfidenzintervalle")
_ODDS_RATIO_WORDS = "Odds Ratio"
_EMPTY_SET_WORDS = "die leere Menge"
_SILENT_MARKS = SilentMarks(
    language="de",
    prime="Strich",
    towards="nach",
    double_prime="zwei Strich",
    check="Häkchen",
    cross="Kreuz",
    tilde="Tilde",
    distributed="ist verteilt wie",
    transposed="transponiert",
    times="mal",
    between={
        "∧": "und",
        "∨": "oder",
        "∘": "verknüpft mit",
        "÷": "geteilt durch",
        "≲": "kleiner als oder etwa",
        "≳": "größer als oder etwa",
        "≃": "ungefähr gleich",
        "≅": "kongruent zu",
        "⊕": "Plus im Kreis",
        "⊗": "Mal im Kreis",
        "⊙": "Punkt im Kreis",
        "⊖": "Minus im Kreis",
        "◦": "verknüpft mit",
        "⋆": "Stern",
        "⊢": "beweist",
        "⊨": "erfüllt",
        "∖": "ohne",
        "⊎": "disjunkt vereinigt mit",
        "⊔": "eckig vereinigt mit",
        "⊓": "eckig geschnitten mit",
        "⋈": "verbunden mit",
        "⋉": "semidirektes Produkt mit",
        "⋊": "semidirektes Produkt mit",
        "↦": "wird abgebildet auf",
        "⟼": "wird abgebildet auf",
        "≔": "ist definiert als",
        ":=": "ist definiert als",
        "≜": "ist definiert als",
        "≝": "ist definiert als",
        "≻": "kommt nach",
        "≺": "kommt vor",
        "⪰": "kommt nach oder ist gleich",
        "≽": "kommt nach oder ist gleich",
        "⪯": "kommt vor oder ist gleich",
        "≼": "kommt vor oder ist gleich",
    },
    before={
        "¬": "nicht",
        "∑": "Summe",
        "∏": "Produkt",
        "⋃": "Vereinigung",
        "⋂": "Durchschnitt",
        "⨁": "direkte Summe",
        "⨂": "Tensorprodukt",
        "⋀": "Konjunktion",
        "⋁": "Disjunktion",
        "∮": "Ringintegral",
    },
    over=OVER_DE,
    h_bar="h-quer",
    powers={"²": "Quadrat", "³": "hoch 3", "^": "hoch"},
)
_SQUARED_WORDS = frozenset({*_SQUARED_NAMES.values(), _PARTIAL + _SQUARED_NAMES["η"]})
WORDS_DE = Words(
    signs=MappingProxyType(OPERATORS_DE),
    arrows=MappingProxyType(ARROWS_DE),
    names=_SQUARED_WORDS | {*_CI_WORDS, _ODDS_RATIO_WORDS},
    squared=_SQUARED_WORDS,
    joined=frozenset(said for said in DERIVES_DE.values() if " " in said),
    before_number=frozenset({_DF_WORD}),
)

# S-de-4: confidence intervals; "95 %-KI" puts a hyphen between, "95-%-KI" one before "%"
# too (#2041). A "KI" a hyphen joins to a word opens a compound ("50 % KI-Anteil" may be
# Künstliche Intelligenz), left as printed (#2039)
CI_DE = re.compile(r"(?<![\w′'])(?P<name>KI|CI)(?P<plural>s)?(?![\w′']|-[^\W\d_])")
AFTER_PERCENT_DE = re.compile(r"[\d⁰¹²³⁴⁵⁶⁷⁸⁹][\])]?(?:\s?|-)%\s*-?\Z")
_HYPHEN_JOINED = "-%-"  # "95-%-KI": the hyphens join it all, as the bracketed row reads it
_SENTENCE_STOP = re.compile(r"[.!?](?!\d)")
_SPACES = re.compile(r"\s*")
_LINK_HINT = re.compile(r"https?://|www\.|@|doi|arxiv", re.IGNORECASE)
_SIGNED = r"[−\u2013-]?(?:\d+(?:[.,]\d+)?|[.,]\d+)"
_INTERVAL = re.compile(
    r"\s*(?:[=:]\s*)?(?P<open>[\[(]\s*)(?P<a>" + _SIGNED + r")(?P<sep>" + _PAIR + r")"
    r"(?P<b>" + _SIGNED + r")(?P<close>\s*[\])])(?!\s?[\u00bc-\u00be\u2150-\u215e])"
)
# what makes a "KI" without a percentage a confidence interval and not "Künstliche Intelligenz"
# (#2652): an interval in brackets, "=" and a number, ":" and a range, a range of decimals in
# brackets, the level in brackets; "KI (z. B. ChatGPT)", "KI [3]" and "KI: 5 Thesen" are none of
# these, nor are the sources "KI [1,2–4]", so a square bracket needs a "0," or a decimal point
# nor is a pair of whole numbers with a number glued to its end ("KI [1; 3],1"), which no rule
# reads as an interval (#2795)
_RANGE = _SIGNED + r"\s*%?\s*(?:bis|[\u2012-\u2014\u2212;-]|,\s)\s*" + _SIGNED
_KI_INTERVAL = re.compile(
    r"(?!\s*(?:[=:]\s*)?[\[(]\s*\d+"
    + _PAIR
    + r"\d+\s*[\])][.,]?\d)(?:"
    + "|".join(
        (
            r"\s*(?:[=:]\s*)?[\[(]\s*" + _SIGNED + _PAIR + _SIGNED + r"\s*[\])]",
            r"\s*(?:[=:]\s*)?\(\s*(?=[^)]*\d[.,]\d)" + _RANGE,
            r"\s*(?:[=:]\s*)?\[\s*(?=[^\]]*(?:(?<!\d)0,|\d\.)\d)" + _RANGE,
            r"\s*[\[(]\s*\d+(?:,\d+)?\s*%\s*[\])]",
            r"\s*=\s*[\[(]?\s*" + _SIGNED,
            # not things counted: "KI: 1–3 Systeme"
            r"\s*:\s*" + _RANGE + r"(?![\d.,]*\d|\s+[A-ZÄÖÜ][a-zäöüß])",
        )
    )
    + ")"
)
_JOIN = re.compile(r"\s*(?:,\s*)?(?:und|oder|bzw\.)(?=[\s\[(])|\s*[,;]")
# and an x the units step may read "mal" ("[1; 2] x3")
_FULL_STOP = re.compile(r"\.(?:\s|\Z)")  # a full stop that ends a sentence
_JOINED_NUMBER = re.compile(r"\s*[\u2013\u2014\u2012:/-]\s*[\u2212-]?[.,]?\d|\s?[xX×]|[.,]\d")


def say_decimal(number: str) -> str:
    """A number as German reads it: "2,45" and "2.45" are "2 Komma 4 5", ".05" "0 Komma 0 5"."""
    if number.startswith("\u2013"):  # a minus printed as an en dash (#2887)
        return f"minus {say_decimal(number[1:])}"
    sign = number[0] if number[:1] in "\u2212-" else ""
    body = number[len(sign) :]
    if not re.fullmatch(r"\d*[.,]\d+", body):
        return number
    whole, fraction = re.split(r"[.,]", body, maxsplit=1)
    return f"{sign}{whole or '0'} Komma {' '.join(fraction)}"


def find_statistics_de(
    text: str,
    plain: str,
    after_percent: frozenset[int] | None = None,
    brackets: Mapping[int, int] | None = None,
) -> list[Candidate]:
    """The German statistics rules but the comparison signs, most specific first;
    `after_percent`, where given, says which "KI" stands after a percentage, and `brackets`
    which bracket follows a "KI" (as in statistics.py)."""
    return [
        *_time_spans(plain),
        *_degrees_of_freedom(text, plain),
        *squared(text, plain, _SQUARED_NAMES, _PARTIAL),
        *_confidence_intervals(text, plain, after_percent, brackets),
        *odds_ratios(plain, _ODDS_RATIO_WORDS),
        *empty_sets(plain, _EMPTY_SET_WORDS),
        *silent_marks(plain, _SILENT_MARKS),
        *dropped_signs(plain, "de"),
    ]


# "in < 5 min", "dauerte > 3 Tage", "(< 24 h)"; "t < 5 s" stays a variable's comparison (#2772)
_TIME_SPAN = re.compile(
    r"(?:(?<=[a-zäöüß]{2}\s)|(?<=\())(?P<all>(?P<sign>[<>])\s?)(?=\d+(?:,\d+)?\s?"
    r"(?:min|h|s|d|Std\.|Sekunden|Minuten|Stunden|Tagen?|Wochen?|Monaten?|Jahren?)(?![\w/]))"
)


# "sank auf <500": an amount after a preposition; and people by their age, "waren >65 J." (#2786)
_AFTER_PREPOSITION = re.compile(r"\b(?:auf|um|bei|in|mit|von)\s(?P<all>(?P<sign>[<>])\s?)(?=\d)")
_AGES = re.compile(
    r"\b(?:war|waren|ist|sind|und|oder|Alter|Patient(?:en|innen)|Personen|Kindern?|Frauen|Männern?"
    r"|Mädchen|Jungen|Jugendlichen?|Erwachsenen?|Probanden|Teilnehmern?)\s"
    r"(?:\d[\d.]*\s(?:\([^()]{1,12}\)\s)?)?"
    r"(?P<all>(?P<sign>[<>])\s?)(?=\d{1,3}\s?(?:J\.|Jahren?(?!\w)))"
)


_YEARS_OLD = re.compile(r"\d+\s?(?:J\.|Jahre?)\salt(?!\w)")


def under_an_age(text: str, number: int) -> bool:
    """True if the "<" before the number at `number` is read "unter", which asks for the dative:
    "Kinder unter 5 Jahren", but "unter 5 Jahre alt" (#2937)."""
    return any(
        match.end("all") == number and match["sign"] == "<"
        for match in _AGES.finditer(text, max(0, number - 48), number + 12)
        if not _YEARS_OLD.match(text, number)
    )


def _time_spans(plain: str) -> list[Candidate]:
    found = []
    ages = {match.start("all"): match for match in _AGES.finditer(plain)}
    for match in ages.values():
        said = "unter " if match["sign"] == "<" else "über "
        found.append(Candidate(*match.span("all"), said, f'"{match["sign"]}" before an age'))
    amounts = {match.start("all"): match for match in _AFTER_PREPOSITION.finditer(plain)}
    amounts |= {match.start("all"): match for match in _TIME_SPAN.finditer(plain)}
    for start, match in sorted(amounts.items()):
        if start in ages:
            continue
        said = "weniger als " if match["sign"] == "<" else "mehr als "
        reason = f'sign "{match["sign"]}" read as "{said.strip()}"'
        found.append(Candidate(*match.span("all"), said, reason))
    return found


def _number(printed: str) -> str:
    """A number inside a df bracket as German reads it: "1.234" (a count) is "1234"."""
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", printed):
        return printed.replace(".", "")
    return say_decimal(printed)


def _degrees_of_freedom(text: str, plain: str) -> list[Candidate]:
    found = []
    for match in (
        *_DF.finditer(plain),
        *_DF_SPACED.finditer(plain),
        *DF_OF_A_LOST_INDEX.finditer(plain),
    ):
        start, end = match.span("paren")
        if match.groupdict().get("gap"):
            start = match.start("gap")  # "t (34)" reads "t mit 34 …", one space
        a = _number(match["a"])
        if match["n"]:
            n = re.sub(r"\s*=\s*", " gleich ", match["n"]).replace(".", "")
            words = f" {_DF_WORD} {a} {_degrees(match['a'])}, {n}"
        elif match["b"]:
            words = f" {_DF_WORD} {a} und {_number(match['b'])} Freiheitsgraden"
        else:
            words = f" {_DF_WORD} {a} {_degrees(match['a'])}"
        found.append(
            Candidate(
                start,
                end,
                words,
                f'degrees of freedom "{text[start:end]}" read as "{words.strip()}"',
            )
        )
    return found


def _degrees(number: str) -> str:
    return "Freiheitsgrad" if number == "1" else "Freiheitsgraden"


def _confidence_intervals(
    text: str,
    plain: str,
    after_percent: frozenset[int] | None = None,
    brackets: Mapping[int, int] | None = None,
) -> list[Candidate]:
    found = []
    for match, intervals in ci_runs_de(plain, after_percent, brackets):
        start, end = match.span()
        if (
            plain[start - 1 : start] == "-"
            and not plain.endswith(_HYPHEN_JOINED, 0, start)
            and _after_a_percentage(plain, start, after_percent)
        ):
            start -= 1  # "95 %-KI" reads "95 % Konfidenzintervall"
        words = _CI_WORDS[1] if match["plural"] else _CI_WORDS[0]
        reading = padded(text, start, end, words)
        if start == match.start():
            # "Jh.CI", "1 %KI", "1<CI": no space after a sign, which would have the
            # abbreviations step read "Jh.", the units step "1 %" or the "<" read on a second
            # run but not on the first
            reading = reading.lstrip()
        if _SENTENCE_STOP.match(plain, end) or plain.startswith(".", end):
            # "50 % KI." is no "Konfidenzintervall ." (#1983); before "KI.5" a space would
            # make ".5" a number of its own, read "0 Komma 5" on a second run (#2040)
            reading = reading.rstrip()
        found.append(Candidate(start, end, reading, f'"{text[start:end]}" read as "{words}"'))
        found += [_interval(text, interval) for interval in intervals]
    return found


def ci_runs_de(
    plain: str,
    after_percent: frozenset[int] | None = None,
    brackets: Mapping[int, int] | None = None,
) -> Iterator[tuple[re.Match[str], list[re.Match[str]]]]:
    """Each "KI" or "CI" read as words, with the intervals read after it (as `_ci_runs` in
    statistics.py, with German number pairs). `after_percent`, where given, says which "KI"
    stands after a percentage; otherwise the text before it does. `brackets` gives the
    bracket after a "KI" past the citations that go (#2795)."""
    removed: Sequence[tuple[int, int]] | None = None  # the links step's, when needed
    starts: list[int] = []
    for match in CI_DE.finditer(plain):
        start, end = match.span()
        percent = _after_a_percentage(plain, start, after_percent)
        at = end
        ahead = _KI_INTERVAL if match["name"] == "KI" else BEFORE_CI_THING
        if not ahead.match(plain, end):
            # "KI unter https://x.org [1; 2]": the links step removes what stands between, so
            # a second run sees the bracket right after "KI" (#101)
            if removed is None:
                found = _LINK_HINT.search(plain) is not None
                removed = unread_in(Unread.LINKS, plain, "de") if found else ()
                starts = [removal_start for removal_start, _ in removed]
            at = _past_removals(plain, end, removed, starts)
            if brackets and not percent and match["name"] == "KI" and at == end:
                at = brackets.get(end, at)
        if not percent and (not ahead.match(plain, at) or defines_short_form(plain, start, "de")):
            continue
        intervals = []
        interval = _INTERVAL.match(plain, at)
        while interval is not None and len(intervals) < MAX_JOINED_INTERVALS:
            if unit_follows(plain, interval.end(), "de") or _JOINED_NUMBER.match(
                plain, interval.end()
            ):
                break  # "[1; 2] N", "[1; 2]–3": "1 bis 2 N" and "2 –3" would be read again
            intervals.append(interval)
            joined = _JOIN.match(plain, interval.end())
            interval = _INTERVAL.match(plain, joined.end()) if joined else None
        yield match, intervals


def _after_a_percentage(plain: str, start: int, after_percent: frozenset[int] | None) -> bool:
    if after_percent is not None:
        return start in after_percent
    return AFTER_PERCENT_DE.search(plain, max(0, start - WINDOW), start) is not None


def _past_removals(
    plain: str, at: int, removed: Sequence[tuple[int, int]], starts: list[int]
) -> int:
    """Where the text after `at` goes on once the removals that start right there (after
    white space only) are made; `starts` are the removals' starts, in order."""
    while True:
        ahead = _SPACES.match(plain, at).end()  # type: ignore[union-attr]
        index = bisect.bisect_right(starts, ahead) - 1
        if index < 0 or removed[index][1] <= at:
            return at
        at = removed[index][1]


def _interval(text: str, interval: re.Match[str]) -> Candidate:
    """The whole bracket read as "1 Komma 2 bis 3 Komma 4"."""
    start, end = interval.start("open"), interval.end("close")
    words = f"{say_decimal(interval['a'])} bis {say_decimal(interval['b'])}"
    reading = padded(text, start, end, words)
    if _FULL_STOP.match(text, end):
        reading = reading.rstrip()  # "[1,1; 4,8]." reads "4 Komma 8.", no space before it
    return Candidate(
        start, end, reading, f'confidence interval "{text[start:end]}" read as "{words}"'
    )
