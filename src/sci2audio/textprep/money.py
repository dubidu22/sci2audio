"""Amounts with a currency, percentage points and ranges of decades.

The English voice says "US$5" as "us five dollars", with the pronoun, and "A$20" as "a twenty
dollars" (#2720); it drops the yen sign and spells "USD" (#2722). Such an amount is read whole, with
the currency after it as it is spoken: "5 US dollars". An amount with a plain "$", "£" or "€" is
the English voice's own to say; the German one says "$5" as "Dollar fünf"."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import NamedTuple

from sci2audio.textprep.notation import Candidate


class _Currency(NamedTuple):
    one: str
    many: str
    cent: str = ""  # its hundredth, where a price names it: "5 US cents"
    cents: str = ""


def _dollar(country: str) -> _Currency:
    return _Currency(f"{country} dollar", f"{country} dollars", "cent", "cents")


# before an amount; "$", "\u00a3" and "\u20ac" are the voice's own to say
_BEFORE_EN = {
    "US$": _dollar("US"),
    "U.S.$": _dollar("US"),
    "USD": _dollar("US"),
    "A$": _dollar("Australian"),
    "AU$": _dollar("Australian"),
    "AUD": _dollar("Australian"),
    "C$": _dollar("Canadian"),
    "CA$": _dollar("Canadian"),
    "CAN$": _dollar("Canadian"),
    "CAD": _dollar("Canadian"),
    "NZ$": _dollar("New Zealand"),
    "HK$": _dollar("Hong Kong"),
    "S$": _dollar("Singapore"),
    "SG$": _dollar("Singapore"),
    "NT$": _dollar("New Taiwan"),
    "R$": _Currency("real", "reais"),
    "EUR": _Currency("euro", "euros"),
    "GBP": _Currency("pound", "pounds"),
    "CHF": _Currency("Swiss franc", "Swiss francs"),
    "\u00a5": _Currency("yen", "yen"),
    "JPY": _Currency("yen", "yen"),
    "RMB": _Currency("yuan", "yuan"),
    "CNY": _Currency("yuan", "yuan"),
    "\u20b9": _Currency("rupee", "rupees"),
    "Rs.": _Currency("rupee", "rupees"),
    "INR": _Currency("Indian rupee", "Indian rupees"),
    "\u20a9": _Currency("won", "won"),
    "KRW": _Currency("won", "won"),
    "SEK": _Currency("Swedish krona", "Swedish kronor"),
    "NOK": _Currency("Norwegian krone", "Norwegian kroner"),
    "DKK": _Currency("Danish krone", "Danish kroner"),
}
# codes that a paper may use for something else, each a disease, a drug, a ratio, a cell line or a
# population: read only with a magnitude or a grouped amount ("CHF 1,200", "EUR 5 million")
_UNSURE = frozenset({"EUR", "GBP", "CHF", "AUD", "CAD", "INR", "DKK", "SEK", "NOK"})
_MOLAR = _UNSURE - {"EUR", "GBP", "CHF"}
CURRENCIES = frozenset(name for sign in _BEFORE_EN.values() for name in (sign.one, sign.many))
_MAGNITUDES = {
    "k": "thousand",
    "K": "thousand",
    "m": "million",
    "M": "million",
    "mn": "million",
    "b": "billion",
    "B": "billion",
    "bn": "billion",
    "tn": "trillion",
}
_PER = {
    "h": "hour",
    "hr": "hour",
    "d": "day",
    "yr": "year",
    "kg": "kilogram",
    "t": "ton",
    "W": "watt",
    "kW": "kilowatt",
    "kWh": "kilowatt hour",
    "MWh": "megawatt hour",
    "L": "litre",
    "l": "litre",
}
_NUMBER = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_SIGNS = "|".join(sorted(map(re.escape, _BEFORE_EN), key=len, reverse=True))
_GREAT = "|".join(sorted(_MAGNITUDES, key=len, reverse=True))
_WORDS = "hundred|thousand|million|billion|trillion|crore|lakh"
_AMOUNT = re.compile(
    rf"(?<![\w$.])(?<!\d:)(?P<sign>{_SIGNS}) ?(?P<low>{_NUMBER})"
    rf"(?: ?(?:[\u2013\u2014-] ?(?:(?:{_SIGNS}|\$) ?)?|to )(?P<high>{_NUMBER}))?"
    # "US$3 bn" with a space, and "bn." inside a sentence (#2970)
    rf"(?:[ -]?(?P<words>{_WORDS})(?!\w)|[ \u00a0]?(?P<great>{_GREAT})(?!\w)(?:\.(?=\s[a-z]))?)?"
    r"(?![\w$]|[.,]\d|\s?(?:%|per ?cent))(?:/(?P<per>[A-Za-z]+)(?![\w/^]))?"
)
# "(in 2010 US$)", "million US$": the sign alone, after a number or in a bracket
_ALONE = re.compile(
    rf"(?:(?<=\d )|(?<=llion )|(?<=\())(?=[A-Z.]+\$)(?P<sign>{_SIGNS})(?! ?\d|\w)"
    rf"|(?<=(?:llion|usand) )(?=[A-Z]{{3}})(?P<code>{_SIGNS})(?!\w)"
)
# "5m USD", "2.5 bn EUR"
_GREAT_BEFORE = re.compile(
    rf"(?<![\w$\u00a3\u20ac\u00a5.,])(?:{_NUMBER})(?P<tail> ?(?P<great>{_GREAT}) ?(?=[A-Z]{{3}})"
    rf"(?P<code>{_SIGNS}))(?!\w)"
)
_A = re.compile(r"(?<!\w)an? \Z", re.IGNORECASE)
_A_NOUN = re.compile(r" [a-z]{3}")
# a plain sign takes "m" too, which is a metre after any other number
_MILLIONS = re.compile(rf"(?<![\w$])[$£€¥](?:{_NUMBER}) ?(?P<m>m)(?![\w/^²³])")


def _said(number: str) -> str:
    """The number of a price as it is spoken: grouped, and a last zero after its point named."""
    whole, _, decimals = number.replace(",", "").partition(".")
    grouped = f"{int(whole):,}"
    if not decimals:
        return grouped
    if decimals.endswith("0"):
        return f"{grouped} point {' '.join(decimals)}"
    return f"{grouped}.{decimals}"


# the end of an amount before a currency sign, and a year after it: "500 \u20ac 2019" (#2985)
_AN_AMOUNT = re.compile(
    r"(?:(?P<great>(?:[Mm]illion|[Bb]illion|[Tt]rillion|thousand|Millionen|Milliarden?|Billionen"
    r"|Tausend|(?<!\w)(?:mn|bn|tn)|M(?:io|rd)\.?|Bio\.|Tsd\.?))|(?P<number>(?<![\w.,])\d[\d.,]*))"
    r"[ \u00a0]\Z"
)
_YEAR = re.compile(r"(?:19|20)\d\d")


def _of_the_amount_before(text: str, sign: int, number: str, more: bool) -> bool:
    """Whether the currency at `sign` belongs to the amount before it: always after a magnitude,
    and after a number if the `number` that follows is a year, with no `more` to it (a magnitude
    or a second number)."""
    before = _AN_AMOUNT.search(text, max(0, sign - 24), sign)
    if before is None or before["great"]:
        return before is not None
    # "In 2019 \u20ac 2000": after a year the sign goes with what follows
    return not more and bool(_YEAR.fullmatch(number)) and not _YEAR.fullmatch(before["number"])


def amounts_en(text: str) -> Iterator[Candidate]:
    """Each amount after a currency, read "5 million US dollars"."""
    for match in _AMOUNT.finditer(text):
        currency = _BEFORE_EN[match["sign"]]
        great = match["words"] or _MAGNITUDES.get(match["great"] or "")
        low, high, end = match["low"], match["high"], match.end()
        if match["sign"] in _UNSURE and not great and "," not in low:
            continue
        if _of_the_amount_before(text, match.start(), low, bool(great or high)):
            sign_end = match.end("sign")
            whole_amounts = _GREAT_BEFORE.finditer(text, max(0, match.start() - 24), sign_end)
            if any(found.end() == sign_end for found in whole_amounts):
                continue  # "5 bn USD 2019": read below, magnitude and all
            said = f"{currency.many} "
            yield Candidate(
                match.start(),
                match.start("low"),
                said,
                f'"{match["sign"]}" read as "{currency.many}"',
            )
            continue
        if match["sign"] in _MOLAR and re.search(r"\d[ \u00a0][mM]\.?\Z", match[0]):
            continue  # "CAD 2 M" may be a solution
        # "a US$5 million grant": the currency stands before a noun
        lead = _A.search(text, max(0, match.start() - 4), match.start())
        one = lead is not None and _A_NOUN.match(text, end) is not None
        whole, _, cents = low.partition(".")
        wholes = int(whole.replace(",", ""))
        if currency.cents and len(cents) == 2 and not high and not great:
            named = currency.cent if one or cents == "01" else currency.cents
            said = f"{int(cents)} {named}"
            if not wholes and int(cents):  # "5 US cents"
                said = f"{int(cents)} {currency.one.removesuffix('dollar')}{named}"
            else:
                noun = currency.one if one or wholes == 1 else currency.many
                said = f"{_said(whole)} {noun}" + (f" and {said}" if int(cents) else "")
        else:
            single = one or (low == "1" and not high and not great)
            said = _said(low) + (f" to {_said(high)}" if high else "")
            said += f" {great}" if great else ""
            said += f" {currency.one if single else currency.many}"
        if match["per"]:
            said += f" per {_PER.get(match['per'], match['per'])}"
        yield Candidate(match.start(), end, said, f'"{match[0]}" read as "{said}"')
    for match in _ALONE.finditer(text):
        said = _BEFORE_EN[match["sign"] or match["code"]].many
        yield Candidate(match.start(), match.end(), said, f'"{match[0]}" read as "{said}"')
    for match in _GREAT_BEFORE.finditer(text):
        if match["code"] in _UNSURE and " M" in match["tail"]:
            continue  # "2 M CAD" may be a solution
        said = f" {_MAGNITUDES[match['great']]} {_BEFORE_EN[match['code']].many}"
        yield Candidate(*match.span("tail"), said, f'"{match["tail"]}" read as "{said.strip()}"')
    for match in _MILLIONS.finditer(text):
        start = match.start("m")
        lead = "" if text[start - 1] == " " else " "
        yield Candidate(start, start + 1, f"{lead}million", '"m" after a price read as "million"')


# "pp" is pages too: only beside a word for a change or after a decimal
_CHANGE = (
    "increase|decrease|gain|drop|rise|fall|decline|reduction|improvement|difference|change|gap"
)
_POINTS = re.compile(
    r"(?:(?P<by>(?<!\w)(?:by|up|down|[+\u2212\u00b1]) ?)(?:about |around |over |only )?"
    r"(?:\d+(?:\.\d+)?(?: ?(?:to|and|[\u2013-]) ?))?\d+(?:\.\d+)?"
    r"|(?<![\w.,])\d+(?:\.\d+)?)(?P<pp> ?pp)(?!\w|\. ?\d)"
)
_FRONT_PAGES = re.compile(r"(?<!\w)[ivxlcIVXLC]+,? \Z")
_CHANGED = re.compile(rf" (?:\w+ )?(?:{_CHANGE})(?!\w)|,? (?:higher|lower|more|less)(?!\w)")


def points_en(text: str) -> Iterator[Candidate]:
    """ "5 pp" of a change, read "5 percentage points"."""
    for match in _POINTS.finditer(text):
        if _FRONT_PAGES.search(text, max(0, match.start() - 12), match.start()):
            continue  # "xii + 340 pp.": a book's pages (#2939)
        end = match.end()
        before = _CHANGED.match(text, end)
        if not (match["by"] or before or "." in match[0]):
            continue
        point = "point" if before and before[0].rstrip().endswith(tuple(_CHANGE.split("|"))) else ""
        said = f" percentage {point or 'points'}"
        yield Candidate(*match.span("pp"), said, f'"pp" after a change read as "{said.strip()}"')


_DECADES = re.compile(
    r"(?<![\w.,-])(?P<first>(?:1\d|20)\d0)s?(?P<dash>[\u2013\u2014-])'?(?P<last>\d0)s(?!\w)"
)


def decades_en(text: str) -> Iterator[Candidate]:
    """ "1950-60s" and "1950s-60s", read "1950s to 60s"."""
    for match in _DECADES.finditer(text):
        if int(match["first"][2:]) < int(match["last"]):
            said = f"{match['first']}s to {match['last']}s"
            yield Candidate(*match.span(), said, f'"{match[0]}" read as "{said}"')


# two full decades: "the 1990s" to "2000s" (#2757)
_FULL_DECADES = re.compile(
    r"(?<![\w.,-])(?P<first>(?:1\d|20)\d0)s(?P<all>\s?[\u2013\u2014-]\s?)(?=(?P<last>(?:1\d|20)\d0)s(?!\w))"
)


def _full_decades_en(text: str) -> Iterator[Candidate]:
    for match in _FULL_DECADES.finditer(text):
        if int(match["first"]) < int(match["last"]):
            yield Candidate(*match.span("all"), " to ", "a range of decades")


def short_amounts_en(text: str) -> Iterator[Candidate]:
    """Every reading of this module in `text`."""
    yield from amounts_en(text)
    yield from points_en(text)
    yield from decades_en(text)
    yield from _full_decades_en(text)


_BEFORE_DE = {
    "US$": "US-Dollar",
    "USD": "US-Dollar",
    "$": "Dollar",
    "\u00a3": "Pfund",
    "\u20ac": "Euro",
    "EUR": "Euro",
    "CHF": "Schweizer Franken",
    "\u00a5": "Yen",
    "JPY": "Yen",
    "RMB": "Yuan",
    "CNY": "Yuan",
}
_GREAT_DE = {
    "Mio.": ("Million", "Millionen"),
    "Mio": ("Million", "Millionen"),
    "Millionen": ("Million", "Millionen"),
    "Million": ("Million", "Millionen"),
    "Bio.": ("Billion", "Billionen"),
    "Mrd.": ("Milliarde", "Milliarden"),
    "Mrd": ("Milliarde", "Milliarden"),
    "Milliarden": ("Milliarde", "Milliarden"),
    "Milliarde": ("Milliarde", "Milliarden"),
    "Tsd.": ("Tausend", "Tausend"),
}
_NUMBER_DE = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?"
_AMOUNT_DE = re.compile(
    r"(?<![\w$.])(?<!\d:)"
    rf"(?P<sign>{'|'.join(sorted(map(re.escape, _BEFORE_DE), key=len, reverse=True))})"
    rf"[ \u00a0]?(?P<low>{_NUMBER_DE})(?: ?(?:[\u2013\u2014-]|bis) ?(?P<high>{_NUMBER_DE}))?"
    rf"(?: (?P<great>{'|'.join(sorted(map(re.escape, _GREAT_DE), key=len, reverse=True))})(?!\w))?"
    r"(?![^\WxX]|[xX][^\W\d]|\$|[.,]\d|\s?(?:%|Prozent)|/\w)"
)


def _said_de(number: str) -> str:
    whole, _, decimals = number.replace(".", "").partition(",")
    return f"{int(whole)} Komma {' '.join(decimals)}" if decimals else str(int(whole))


def amounts_before_de(text: str) -> Iterator[Candidate]:
    """Each amount after its currency, read as if it stood before it: "$5" as "5 Dollar"."""
    for match in _AMOUNT_DE.finditer(text):
        low, high, great, currency = (
            match["low"],
            match["high"],
            match["great"],
            _BEFORE_DE[match["sign"]],
        )
        if _of_the_amount_before(text, match.start(), low, bool(great or high)):
            continue  # the units step reads "500 €" and "1,2 Mrd. €" whole
        said = _said_de(low) + (f" bis {_said_de(high)}" if high else "")
        if great:
            one, many = _GREAT_DE[great]
            feminine = "eine" if one.endswith(("n", "e")) else "ein"
            said = f"{feminine} {one}" if said == "1" else f"{said} {many}"
        elif said == "1":
            said = "ein"
        end = match.end()
        stop = great is not None and great.endswith(".") and not text[end:].strip()
        said += f" {currency}{'.' if stop else ''}"
        yield Candidate(match.start(), end, said, f'"{match[0]}" read as "{said}"')


# "$0.0025 per token", "$1.0850": the voice says a price of three decimals or more with no
# currency at all, and "$1 point 0 8 5 0" as one dollar (#3044)
_FINE = re.compile(
    r"(?<![\w$\u20ac\u00a3\u00a5])(?P<sign>[$\u20ac\u00a3])(?P<number>\d[\d,]*\.\d{3,})"
    r"(?P<great>[ \u00a0](?:million|billion|trillion)(?!\w))?"
    r"(?![\w%]|[.,]\d|[ \u00a0]?(?:bn|mn?)(?!\w))"
)
_FINE_NAMES = {
    "$": ("dollar", "dollars"),
    "\u20ac": ("euro", "euros"),
    "\u00a3": ("pound", "pounds"),
}
_FINE_BEFORE = re.compile(r"(?<!\w)(?:an?|the|this|that|each|every)[ \u00a0]\Z", re.IGNORECASE)
_FINE_AFTER = re.compile(
    r"[ \u00a0](?!(?:per|an?|each|for|in|on|and|or|to|of|at|by|with|from|than|is|was|were|are"
    r"|when)\b)"
    r"[a-z]{2}"
)


def fine_prices_en(text: str) -> Iterator[Candidate]:
    """Each price with three decimals or more, its currency said after it."""
    for match in _FINE.finditer(text):
        number, great = match["number"], match["great"] or ""
        if great and not number.endswith("0"):
            continue  # "$1.255 million" is said right as printed
        whole, _, decimals = number.partition(".")
        said = f"{whole} point {' '.join(decimals)}" if number.endswith("0") else number
        one = _FINE_BEFORE.search(text, max(0, match.start() - 7), match.start())
        single = one is not None and _FINE_AFTER.match(text, match.end()) is not None
        said = f"{said}{great} {_FINE_NAMES[match['sign']][0 if single else 1]}"
        yield Candidate(*match.span(), said, f'"{match[0]}" read as "{said}"')
