"""A fraction and the unit after it, said as one amount (#2739): "1/2 mm" is "half a millimetre",
"einen halben Millimeter". The units step reads a unit after a plain number only, so the "mm"
stayed as printed after "1 half".

The names, their spelling and their gender are the unit list's. Which printed units count is
listed here: in "E = 1/2 m v²" and "1/2 in the control group" the letters are none."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.notation import Candidate, slash_labels
from sci2audio.textprep.wordlists import Unit, UnitList, units

_SIGNS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
_PARTS = {
    "en": {
        2: "half", 3: "third", 4: "quarter", 5: "fifth", 6: "sixth", 7: "seventh", 8: "eighth",
        9: "ninth", 10: "tenth", 100: "hundredth", 1000: "thousandth", 12: "twelfth",
        15: "fifteenth", 16: "sixteenth", 20: "twentieth", 25: "twenty-fifth", 30: "thirtieth",
        32: "thirty-second", 40: "fortieth", 50: "fiftieth", 60: "sixtieth", 64: "sixty-fourth",
        125: "hundred-and-twenty-fifth", 200: "two-hundredth", 250: "two-hundred-and-fiftieth",
        500: "five-hundredth", 2000: "two-thousandth",
    },
    "de": {
        3: "Drittel", 4: "Viertel", 5: "Fünftel", 6: "Sechstel", 7: "Siebtel", 8: "Achtel",
        9: "Neuntel", 10: "Zehntel", 100: "Hundertstel", 1000: "Tausendstel", 12: "Zwölftel",
        15: "Fünfzehntel", 16: "Sechzehntel", 20: "Zwanzigstel", 25: "Fünfundzwanzigstel",
        30: "Dreißigstel", 32: "Zweiunddreißigstel", 40: "Vierzigstel", 50: "Fünfzigstel",
        60: "Sechzigstel", 64: "Vierundsechzigstel",
        125: "Hundertfünfundzwanzigstel", 200: "Zweihundertstel", 250: "Zweihundertfünfzigstel",
        500: "Fünfhundertstel", 2000: "Zweitausendstel",
    },
}  # fmt: skip
_PRINTED = (
    "km", "dm", "cm", "mm", "µm", "μm", "nm", "kg", "mg", "µg", "μg", "ng", "mL", "ml", "µL", "μL",
    "µl", "μl", "min", "kV", "mV",
)  # fmt: skip
_INCHES = (16, 32, 64)  # "3/16 inch", while "5/15 mL" is a pair
_LETTERS = "mghsLlVW"  # a unit of one letter may be a variable, so more is asked around it
_PER = ("kg", "mL", "ml", "L", "l", "min", "h", "g", "day", "d", "Tag")
# what a cook measures by the cup: "1/2 c. sugar", "2 c. flour"
IN_A_BOWL = (
    r"(?=\s(?:(?:of|chopped|grated|brown|white|warm|cold|hot|olive|dried|fresh)\s)*(?:flour|sugar|milk|water|butter|rice|oil|c"
    r"ream|broth|stock|salt|pepper|oats|honey|vinegar|cocoa|yeast|cinnamon|vanilla|juice|cheese|"
    r"nuts|raisins|onions?|parsley|soda|starch|yog(?:h)?urt)(?!\w))"
)
# a unit written out, which a fraction leaves alone in digits only: "1/2 hour", "a 1/2-inch pipe"
_WORDS = {
    "en": r"inch|acre|(?<=-)in\.(?=\s[a-z])|hour|mile|minute|second|litre|liter|metre|meter"
    r"|pound|ounce|foot|cup|teaspoon|tablespoon|tsp\.?|tbsp\.?"
    r"|in\.(?=\sto\s\d|\)|\s(?:dia|diam|thick|long|wide|high|deep|tall)(?!\w))"
    rf"|[cC]\.{IN_A_BOWL}"
    # "a \u00bd\u2033 pipe" (#3058)
    "|(?<=[\u00bc-\u00be\u2153\u2154])(?:\u2033"
    r"|[\"\u201d](?=\s(?:pipe|bolt|screw|hole|drill|bit|hose|board|nail|plywood)))"
    r"|(?<=\d)[\"\u2033\u201d](?=\s(?:thick|wide|long|deep|high|tall|diameter)(?!\w))",  # #3103
    "de": r"Stunden?|Std\.(?=\s[a-z\u00e4\u00f6\u00fc])|Liter|Meter|Tage?|Jahre?|Kilogramm"
    r"|Pfd\.(?=\s[A-Z\u00c4\u00d6\u00dc])"
    r"|(?<=\d)[\"\u2033\u201d](?=\s(?:dick|breit|lang|tief|hoch|stark)(?!\w))"
    "|Tasse|Flasche|Packung|Dose|Zwiebel|Zitrone|Gurke|Glas|Pfund|Becher|Apfel|Bund|Teel\u00f6ffel|Essl\u00f6ffel|TL|EL",
}
_GENDERS = {
    **dict.fromkeys(("Liter", "Meter", "Tag", "Becher", "Apfel", "Bund"), "m"),
    **dict.fromkeys(("Teel\u00f6ffel", "Essl\u00f6ffel", "Zoll"), "m"),
    **dict.fromkeys(("Stunde", "Tasse", "Flasche", "Packung", "Dose", "Zwiebel", "Zitrone"), "f"),
    **dict.fromkeys(("Gurke",), "f"),
    **dict.fromkeys(("Jahr", "Kilogramm", "Glas", "Pfund"), "n"),
}
# what a cook is told to take stands in the accusative: "Man gebe einen halben Teel\u00f6ffel"
_SPOONS = frozenset({"Teel\u00f6ffel", "Essl\u00f6ffel", "Becher", "Apfel", "Bund"})


def _pattern(language: str) -> re.Pattern[str]:
    printed = "|".join(sorted(_PRINTED, key=len, reverse=True))
    return re.compile(
        r"(?<![\w.,/:^\u2010-\u2015\u2212-])(?<!\d[ \u00a0])"
        r"(?:(?P<first>[1-9]/[2-9])(?P<to>[ \u00a0]?[\u2013-][ \u00a0]?))?"
        rf"(?:(?P<n>[1-9]\d?)/(?P<d>[2-9]|10{{1,3}}|125|2[05]0|500|2000|1[256]|2[05]|3[02]|[45]0|6[04])|(?P<sign>[{''.join(_SIGNS)}]))"
        rf"(?P<joint>[ \u00a0]?|-)(?:(?P<unit>{printed}|(?P<letter>[{_LETTERS}]))"
        rf"(?:/(?P<per>{'|'.join(_PER)}))?|(?P<word>{_WORDS[language]}))"
        r"(?![\w/^\u207a\u207b\u00b2\u00b3\u00b9\u2070-\u2079-])"
    )


_FRACTION = {language: _pattern(language) for language in _WORDS}
_FORMULA_BEFORE = re.compile(r"[=+*\u00d7\u00b7<>\u2264\u2265\u2248]\s?\Z")
_PROSE_AFTER = re.compile(r"\Z|[.,;:!?)\]](?!\w)|\s(?:[A-Za-zÄÖÜäöüß]{2}|\(|\[\d)")
_ARTICLE = re.compile(r"(?<!\w)(?:an?|the|this|that|each|every|one|per)[ \u00a0]\Z", re.IGNORECASE)
_NOUN_AFTER = re.compile(
    r"[ \u00a0](?!(?:of|in|at|on|to|and|or|is|was|were|are|for|from|with|than|by|after|before"
    r"|per|wide|long|high|deep|thick|tall)(?!\w))[a-z]{2}"
)
_VOWEL = re.compile(r"[aeiouå]|hour", re.IGNORECASE)
# "einen halben Millimeter breit": a measure before such a word stands in the accusative
_MEASURED = re.compile(
    r"[ \u00a0](?:(?:breit|lang|dick|tief|groß|weit|schwer|alt|entfernt)(?:e[mnrs]?)?|hoch"
    r"|hohe[mnrs]?|später)(?!\w)"
)
# after an article "half" takes its ending from it: "vor einer halben Stunde", "die halbe Stunde"
_HALF_AFTER = {
    **dict.fromkeys(("einer", "einem", "einen", "eines", "der", "dem", "den", "des"), "halben"),
    **dict.fromkeys(("die", "eine", "das", "jede", "alle", "diese"), "halbe"),
}
_WORD_BEFORE = re.compile(r"([^\W\d_]+)[ \u00a0]\Z")


# "Apgar scores of 8/9 at 1/5 min": the first and the fifth minute (#3099)
_APGAR_BEFORE = re.compile(r"\bA(?:pgar|PGAR)(?!\w)[^.;\n]{0,50}\Z")


def fractions_with_units(text: str, language: str) -> Iterator[Candidate]:
    """Each fraction in `text` with its unit; `language` is the job's whole tag, whose region
    spells the unit."""
    short, listed = language.split("-", 1)[0].lower(), units(language)
    if listed is None:
        return
    for match in _FRACTION[short].finditer(text):
        n, d = _SIGNS[match["sign"]] if match["sign"] else (int(match["n"]), int(match["d"]))
        if n >= d or (match["joint"] == "-" and short == "de"):
            continue
        if d > 10 and n > 1 and d not in _INCHES and d not in (100, 1000):
            continue
        if n > 9 and (d not in _INCHES or n % 2 == 0):
            continue
        if slash_labels(text, match.start(), short):
            continue
        if _APGAR_BEFORE.search(text, max(0, match.start() - 60), match.start()):
            continue
        if match["unit"] and not _PROSE_AFTER.match(text, match.end()):
            continue  # "3/4 kg m²", "1/2 m v²"
        before = text[max(0, match.start() - 3) : match.start()]
        if match["letter"] and _FORMULA_BEFORE.search(before):
            continue
        name = _named(match, listed, short)
        if name is None:
            continue
        words = (
            _said_de(text, match, n, d, name, listed)
            if short == "de"
            else _said_en(text, match, n, d, name)
        )
        if match["per"]:
            per = _unit(match["per"], listed)
            if per is None:
                continue
            words += f" {listed.words['per']} {per.singular}"
        if match["first"]:
            words = f"{_bare(match['first'], short)} {'bis' if short == 'de' else 'to'} {words}"
        yield Candidate(*match.span(), words, f'"{match[0]}" read as "{words}"')


def _bare(fraction: str, language: str) -> str:
    """The first fraction of a range, before the unit of the second: "half", "3 Viertel"."""
    n, d = map(int, fraction.split("/"))
    if d == 2:
        return "ein halb" if language == "de" else "half"
    part = _PARTS[language][d]
    if language == "de":
        return f"{'ein' if n == 1 else n} {part}"
    return f"a {part}" if n == 1 else f"{n} {part}s"


_NUMBERS_DE = ("Ein", "Zwei", "Drei", "Vier", "Fünf", "Sechs", "Sieben", "Acht")
_IN_COMPOUND = re.compile(
    r"(?<![\w.,/:^\u2010-\u2015\u2212-])(?P<all>(?P<n>[1-8])/(?P<d>[3-9])-)(?=[A-ZÄÖÜ][a-zäöüß])"
)
_PERCENT_IGE = re.compile(r"(?<=\d)(?P<all>[ \u00a0]?-?%-?)(?=ig(?:e[mnrs]?)?(?!\w))")


# "in 3/4 time", "von 4/4 zu 7/8 Takt": a time signature, no fraction (#2939)
_BEATS = {
    "en": (
        *("", "", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"),
        *("eleven", "twelve"),
    ),
    "de": (
        *("", "", "Zwei", "Drei", "Vier", "F\u00fcnf", "Sechs", "Sieben", "Acht", "Neun", "Zehn"),
        *("Elf", "Zw\u00f6lf"),
    ),
}
_BEAT = {
    "en": {"2": "two", "4": "four", "8": "eight", "16": "sixteen"},
    "de": {"2": "Halbe", "4": "Viertel", "8": "Achtel", "16": "Sechzehntel"},
}
_SIGNATURE = r"(?:[2-9]|1[0-2])/(?:2|4|8|16)"
_TIME_SIGNATURE = {
    "en": re.compile(
        rf"\b(?:[Ii]n|[Tt]o|[Ff]rom|[Ii]nto|[Aa]|[Tt]he|and)\s(?P<n>[2-9]|1[0-2])/(?P<d>2|4|8|16)"
        rf"(?P<gap>)(?=(?:\s(?:to|and|or)\s{_SIGNATURE})?"
        r"\s(?:time(?!s)|rhythm|met(?:er|re)|time\ssignature|beat)(?!\w))"
    ),
    "de": re.compile(r"(?<![\w.,/-])(?P<n>[2-9]|1[0-2])/(?P<d>2|4|8|16)(?P<gap>\s)(?=Takt(?!\w))"),
}


# "The waltz is in 3/4 and the jig in 6/8." (#2988)
_A_PIECE = re.compile(
    r"\b(?:[Ww]altz|[Jj]ig|[Mm]inuet|march|[Mm]azurka|[Pp]olonaise|[Ss]cherzo|[Gg]igue|[Ss]arabande"
    r"|[Rr]ondo|[Pp]iece|[Ss]ong|[Mm]elody|[Rr]hythm|[Tt]empo)\b"
)
_IN_BEATS = re.compile(
    r"\b(?:in|to|from|into)\s(?P<n>[2-9]|1[0-2])/(?P<d>4|8)(?=\s*[.,;:)]|\s(?:and|to|in\sbar|at|with)\s)"
)

_AT_A_TEMPO = re.compile(r"\sat\s(?:[\u2669\u266a]|quarter\snote|eighth\snote)")


def _pieces(text: str) -> Iterator[Candidate]:
    for match in _IN_BEATS.finditer(text):
        if _AT_A_TEMPO.match(text, match.end()) or _A_PIECE.search(
            text, max(0, match.start() - 60), match.start()
        ):
            said = f"{_BEATS['en'][int(match['n'])]}-{_BEAT['en'][match['d']]}"
            yield Candidate(match.start("n"), match.end("d"), said, "a time signature")


def time_signatures(text: str, language: str) -> Iterator[Candidate]:
    if language == "en":
        yield from _pieces(text)
    for match in _TIME_SIGNATURE[language].finditer(text):
        said = f"{_BEATS[language][int(match['n'])]}-{_BEAT[language][match['d']]}"
        said += "-" if match["gap"] else ""
        yield Candidate(match.start("n"), match.end("gap"), said, "a time signature")


def fractions_in_compounds(text: str) -> Iterator[Candidate]:
    """German "2/3-Mehrheit" and "5%ige" (#2749)."""
    for match in _IN_COMPOUND.finditer(text):
        n, d = int(match["n"]), int(match["d"])
        beat = text.startswith("Takt", match.end())
        if (n < d or beat) and not slash_labels(text, match.start(), "de"):
            count = "" if n == 1 and d == 4 else f"{_NUMBERS_DE[n - 1]}-"  # "Viertel-Stunde"
            said = f"{count}{_PARTS['de'][d]}-"
            yield Candidate(*match.span(), said, f'"{match[0]}" read as "{said}"')
    for match in _PERCENT_IGE.finditer(text):
        yield Candidate(*match.span(), "-prozent", f'"{match[0].strip()}" read as "prozent"')


def before_a_noun(text: str, start: int, end: int) -> bool:
    """True where the amount stands between an article and its noun: "a 1/2 mm gap"."""
    article = _ARTICLE.search(text, max(0, start - 8), start)
    return article is not None and _NOUN_AFTER.match(text, end) is not None


def _unit(printed: str, listed: UnitList) -> Unit | None:
    return next((unit for unit in listed.units if printed in unit.printed), None)


def _named(match: re.Match[str], listed: UnitList, language: str) -> Unit | None:
    word = match["word"]
    if word is None:
        return _unit(match["unit"], listed)
    said = {"Stunden": "Stunde", "Std.": "Stunde", "Tage": "Tag", "Jahre": "Jahr", "in.": "inch"}
    said |= {"TL": "Teel\u00f6ffel", "EL": "Essl\u00f6ffel", "Pfd.": "Pfund"}
    said |= {"c.": "cup", "C.": "cup", '"': "inch", "\u2033": "inch", "\u201d": "inch"}
    said |= {"tsp": "teaspoon", "tsp.": "teaspoon", "tbsp": "tablespoon", "tbsp.": "tablespoon"}
    one = "Zoll" if language == "de" and word in '"\u2033\u201d' else said.get(word, word)
    return Unit((), one, one if one == "Zoll" else word, gender=_GENDERS.get(one, ""))


def _said_en(text: str, match: re.Match[str], n: int, d: int, unit: Unit) -> str:
    part = _PARTS["en"][d]
    before = text[max(0, match.start() - 8) : match.start()]
    count = "" if n == 1 else f"{n} "
    if match["joint"] == "-" or (
        _ARTICLE.search(before) and _NOUN_AFTER.match(text, match.end()) and not match["per"]
    ):
        return f"{count}{part} {unit.singular}"  # "a 1/2 mm gap"
    if d == 2 and _ARTICLE.search(before):
        return f"half {unit.singular}"  # "in the 1/2 h before"
    a = "an" if _VOWEL.match(unit.singular) else "a"
    if d == 2:
        return f"half {a} {unit.singular}"
    if n > 1:
        return f"{n} {part}s of {a} {unit.singular}"
    if _ARTICLE.search(before):
        return f"{part} of {a} {unit.singular}"
    return f"{'an' if _VOWEL.match(part) else 'a'} {part} of {a} {unit.singular}"


def _said_de(text: str, match: re.Match[str], n: int, d: int, unit: Unit, listed: UnitList) -> str:
    word = _WORD_BEFORE.search(text, max(0, match.start() - 24), match.start())
    before = word[1].lower() if word else ""
    article = _HALF_AFTER.get(before)
    if before == "ein":
        article = "halber" if unit.gender == "m" else "halbes"
    if article is not None and not _MEASURED.match(text, match.end()):
        if d == 2:
            return f"{article} {unit.singular}"
        if d == 4 and unit.singular == "Stunde" and not match["per"]:
            return "Viertelstunde" if n == 1 else "Dreiviertelstunde"
        return f"{'' if n == 1 else f'{n} '}{_PARTS['de'][d]} {unit.singular}"
    case = "nominative"
    if before in listed.dative:
        case = "dative"
    elif (
        before in listed.accusative
        or _MEASURED.match(text, match.end())
        or unit.singular in _SPOONS
    ):
        case = "accusative"
    ones = listed.ones[case]
    if d == 2:
        if case == "dative" or (case == "accusative" and unit.gender == "m"):
            ending = "en"
        else:
            ending = {"m": "er", "f": "e", "n": "es"}[unit.gender]
        return f"{ones[unit.gender]} halb{ending} {unit.singular}"
    if d == 4 and unit.singular == "Stunde" and not match["per"]:
        return f"{ones['f']} {'Viertelstunde' if n == 1 else 'Dreiviertelstunde'}"
    part = _PARTS["de"][d]
    if n == 1:
        return f"{ones['n']} {part} {unit.singular}"
    return f"{n} {part} {unit.plural}"
