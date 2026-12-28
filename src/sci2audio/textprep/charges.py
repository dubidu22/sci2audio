# ruff: noqa: RUF001
# (minus signs and raised signs are what these rules are about)
"""The plus or minus that marks a cell, a genotype or an ion (#2724): "CD8- cells", "p53-/-
mice", "Cl- efflux", "Ca²⁺", "-log10(p)".

The voices skip a hyphen after a word, so "CD8- cells" was heard as its opposite. A typed hyphen
also joins, waits for its word ("CD4- and CD8-positive") or splits a word at a line end, so it is
a sign only after a known marker or ion and before a noun that takes one."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.notation import Candidate

_SAID = {"-": "minus", "−": "minus", "⁻": "minus", "+": "plus", "⁺": "plus"}
_MINUS = "[-−⁻]"
_SIGN = "[-−⁻+⁺]"
_RAISED_DIGITS = "⁰¹²³⁴-⁹"
_RAISED = _RAISED_DIGITS + "⁺⁻"
# the hyphen of a compound goes with the sign: "CD8⁻-Zellen" is "CD8 minus Zellen"
_HYPHEN = r"(?:-(?=[^\W\d_]))?"
_BEARERS = (
    r"(?:(?:[TB]|NK)[- ])?(?:cells?|mice|mouse|tumou?rs?|cancers?|patients?|women|men|donors?"
    r"|lymphocytes?|thymocytes?|monocytes?|macrophages?|subsets?|populations?|animals?|embryos?"
    r"|littermates?|MEFs?|Zellen|Mäusen?|Tumoren|Patienten|Patientinnen|Tieren?|Embryonen)(?!\w)"
)
# "p53-/-": a knocked out gene. Alone, "+/-" is also "plus or minus"
_GENOTYPE = re.compile(
    rf"(?:(?<=[^\W_])|(?<=[^\W_] )(?=[-−]/[-−]|\+/\+|{_SIGN}/{_SIGN} {_BEARERS})"
    rf"|(?<=\()(?=[-−]/[-−]\)|\+/\+\)))"
    rf"(?P<one>{_SIGN})/(?P<two>{_SIGN})(?!{_SIGN}?/|[{_RAISED}]| ?[\d.])(?:{_HYPHEN})(?![\w+−⁻⁺-])"
)
_COMPOUND = re.compile(
    rf"(?<=[^\W_])(?P<one>{_SIGN})/(?P<two>{_SIGN})-(?=[^\W\d_])",
)
# raised signs: a charge with its number, and a minus, which the voices call "dash". Not after a
# raised number ("a¹²⁺") or the "x" of a product, which a second run reads "times" ("2 x²⁺")
_CHARGE = re.compile(
    rf"(?<=[^\W\d_{_RAISED}])"
    rf"(?<![\d{_RAISED_DIGITS}][xX])(?<![\d{_RAISED_DIGITS}] [xX])"
    rf"(?P<count>[²³⁴])(?P<sign>[⁺⁻])(?![\w{_RAISED}])(?P<hyphen>{_HYPHEN})"
    rf"|(?<=[₀-₉])(?P<count2>[²³⁴])(?P<sign2>[⁺⁻])(?![\w{_RAISED}])(?P<hyphen2>{_HYPHEN})"
)
_RAISED_MINUS = re.compile(
    rf"(?:(?<=[^\W_{_RAISED}])|(?<=[₀-₉]))"
    rf"(?<![\d{_RAISED_DIGITS}][xX])(?<![\d{_RAISED_DIGITS}] [xX])"
    rf"⁻(?![{_RAISED}])(?P<hyphen>{_HYPHEN})"
)
_MARKER = (
    r"(?:CD\d+[a-zA-Z]?|HER2|ER|PR|HR|HIV|HPV|HBV|HCV|EBV|PD-?L?1|HLA-DR|F[Oo][Xx][Pp]3|Ly6[CG]"
    r"|Sca-?1|GFP|B220|EpCAM|IgM|IgD|[Ll]in)"
)
_MARKERS = re.compile(
    rf"(?<![\w-])(?:{_MARKER}(?:{_SIGN}|(?=/))/?)*{_MARKER}-(?= {_BEARERS}|\)|/{_MARKER}{_SIGN})"
)
_MARKED = re.compile(rf"(?<=\w)-(?=\Z|/?{_MARKER}{_SIGN})")
_ION = re.compile(
    r"(?<![\w-])(?:Cl|Br|F|I|OH|HCO[3₃]|NO[23₂₃]|HSO[4₄]|H[2₂]PO[4₄])(?P<sign>-)"
    r"(?= (?:ions?|anions?|channels?|currents?|efflux|influx|fluxe?s?|transport(?:ers?)?|secretion"
    r"|absorption|concentrations?|conductances?|exchangers?|gradients?|Ionen|Kanäle|Ausstrom"
    r"|Einstrom|Konzentration)(?!\w))"
)
_LOG = re.compile(r"(?:(?<=\s)|(?<=[(\[])|(?<!.))-(?=log(?:10|2|₁₀|₂)?(?: ?\(| [A-Za-z](?!\w)))")


def charge_at(text: str, position: int) -> bool:
    """A raised number that the numbers step reads with a following sign."""
    return _CHARGE.match(text, position) is not None


def signs_read(text: str) -> Iterator[Candidate]:
    """The signs of this module in `text`; both languages say "plus" and "minus"."""
    for pattern in (_COMPOUND, _GENOTYPE):
        for match in pattern.finditer(text):
            said = f"{_SAID[match['one']]} {_SAID[match['two']]}"
            yield _read(text, *match.span(), said)
    for match in _CHARGE.finditer(text):
        count, sign = match["count"] or match["count2"], match["sign"] or match["sign2"]
        yield _read(text, *match.span(), f"{'²³⁴'.index(count) + 2} {_SAID[sign]}")
    for match in _RAISED_MINUS.finditer(text):
        yield _read(text, *match.span(), "minus")
    for run in _MARKERS.finditer(text):
        for sign in _MARKED.finditer(run[0]):
            yield _read(text, run.start() + sign.start(), run.start() + sign.end(), "minus")
    for match in _ION.finditer(text):
        yield _read(text, *match.span("sign"), "minus")
    for match in _LOG.finditer(text):
        yield Candidate(*match.span(), "minus ", '"-" read as "minus"')


def _read(text: str, start: int, end: int, said: str) -> Candidate:
    before = "" if text[start - 1 : start] in (" ", "(") else " "
    after = " " if text[end : end + 1].isalpha() else ""
    return Candidate(start, end, f"{before}{said}{after}", f'"{text[start:end]}" read as "{said}"')
