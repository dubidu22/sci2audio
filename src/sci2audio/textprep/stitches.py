"""The stitches of a knitting pattern (#3079): "k3, p2, yo, k2tog" and German "1 U, 2 M re, wdh.",
and those of a crocheted one (#3104): "Ch 3, dc in 2nd ch from hook", "3 Lm, 1 fM".
Elsewhere "k3" is a level and "U" anything, so they are read only in a text that names a stitch
no other field has."""

from __future__ import annotations

import re
from collections.abc import Iterator

_KNITTED = re.compile(r"(?<!\w)(?:[KkPp]\dtog|psso|ssk|yo,|sts(?!\w))")
_A_ROW = re.compile(r"(?<!\w)[KkPp]\d{1,2}(?:tog)?(?=[,;.\s]|\Z)")
_ENGLISH = (
    *(
        (re.compile(rf"(?<!\w)(?P<short>{letter})(?=\d{{1,2}}(?:tog)?(?:[,;.\s]|\Z))"), words)
        for letter, words in (("k", "knit "), ("p", "purl "), ("K", "Knit "), ("P", "Purl "))
    ),
    (re.compile(r"(?<!\w)[KkPp]\d{1,2}(?P<short>tog)(?!\w)"), " together"),
    (re.compile(r"(?<!\w)(?P<short>sl\s?)(?=\d{1,2}(?:[,;.\s]|\Z))"), "slip "),
    (re.compile(r"(?<!\w)(?P<short>Sl\s?)(?=\d{1,2}(?:[,;.\s]|\Z))"), "Slip "),
    (re.compile(r"(?<!\w)(?P<short>psso)(?!\w)"), "pass slipped stitch over"),
    (re.compile(r"(?<!\w)(?P<short>ssk)(?!\w)"), "slip, slip, knit"),
    (re.compile(r"(?<!\w)(?P<short>yo)(?!\w)"), "yarn over"),
    (re.compile(r"\b[Rr](?:ows?|nds?)\s\d[\d\s,and]*\((?P<short>RS)\)"), "right side"),
    (re.compile(r"\b[Rr](?:ows?|nds?)\s\d[\d\s,and]*\((?P<short>WS)\)"), "wrong side"),
    (re.compile(r"[;,]\s(?P<short>rep)(?=\sfrom\s)"), "repeat"),
)
# two of these make a text a crochet pattern's
_CROCHETED = re.compile(
    r"(?<!\w)(?P<stitch>[Cc]h[ -]\d|\d(?:st|nd|rd|th)\sch(?!\w)"
    r"|(?:[Hh]?dc|[Ss]c|tr)(?=\s(?:in|into)\s)|[Ss]l\sst|sk\s\d|from\shook)(?!\w{3})"
)
_CROCHET = (
    *(
        (re.compile(rf"(?<![\w-])(?P<short>{short})(?!\w|\.\w|-(?!\d))"), words)
        for short, words in (
            ("hdc", "half double crochet"),
            ("Hdc", "Half double crochet"),
            ("dc", "double crochet"),
            ("Dc", "Double crochet"),
            ("sc", "single crochet"),
            ("Sc", "Single crochet"),
            ("tr", "treble crochet"),
            ("sl st", "slip stitch"),
            ("Sl st", "Slip stitch"),
            ("(?<!sl )(?<!Sl )st", "stitch"),
            ("(?<!sl )(?<!Sl )sts", "stitches"),
            ("sk", "skip"),
            ("Sk", "Skip"),
            ("sp", "space"),
            ("sps", "spaces"),
            ("beg", "beginning"),
            ("yo", "yarn over"),
        )
    ),
    (re.compile(r"(?<![\w-])(?P<short>ch-)(?=\d)"), "chain "),
    (re.compile(r"(?<![\w-])(?P<short>Ch-)(?=\d)"), "Chain "),
    (re.compile(r"(?<![\w-])(?P<short>ch)(?=\s\d|\sfrom\s|[,;.]|\s(?:and|to)\s)"), "chain"),
    (re.compile(r"(?<![\w-])(?P<short>Ch)(?=\s\d)"), "Chain"),
    (re.compile(r"(?:[;,.]|\A)\s?(?P<short>rep)(?=\sfrom\s)"), "repeat"),
    (re.compile(r"(?:[;,.]|\A)\s?(?P<short>Rep)(?=\sfrom\s)"), "Repeat"),
)
_GEHAEKELT = re.compile(r"(?<![\w,.])\d{1,3}\s(?P<stitch>Lm|fM|h?Stb|Km)(?!\w)")
_HAEKELN = (
    (re.compile(r"(?<=\d\.\s)(?P<short>M)(?=[,;.\s])"), "Masche"),
    *(
        (re.compile(rf"(?<![\w,.])(?!1\s)\d{{1,3}}\s(?P<short>{short})(?!\w)"), words)
        for short, words in (
            ("Lm", "Luftmaschen"),
            ("fM", "feste Maschen"),
            ("Stb", "St\u00e4bchen"),
            ("hStb", "halbe St\u00e4bchen"),
            ("Km", "Kettmaschen"),
        )
    ),
    (re.compile(r"(?<![\w,.])1\s(?P<short>Stb)(?!\w)"), "St\u00e4bchen"),
    (re.compile(r"(?<!\w)(?P<short>zus\.\s(?:abm\.|abmaschen))"), "zusammen abmaschen"),
)
# "1 fM": the one takes its ending from the stitch, so both are read (the numbers step)
_ONE_STITCH = re.compile(r"(?<![\w,.])(?P<all>1\s(?P<stitch>Lm|fM|Km|hStb))(?!\w)")
_ONE = {
    "Lm": "eine Luftmasche",
    "fM": "eine feste Masche",
    "Km": "eine Kettmasche",
    "hStb": "ein halbes St\u00e4bchen",
}
_GESTRICKT = re.compile(r"(?<!\w)\d{1,3}\s(?:M|Maschen?)\s(?:re|li|rechts|links)(?!\w)")
_GERMAN = (
    (re.compile(r"(?<![\w,.])1\s(?P<short>U)(?=[,;.\s])"), "Umschlag"),
    (re.compile(r"(?<![\w,.])(?!1\s)\d{1,2}\s(?P<short>U)(?=[,;.\s])"), "Umschl\u00e4ge"),
    (re.compile(r"(?<!\w)(?P<short>zus\.\sstr\.)(?!\s*\Z|\s[A-Z])"), "zusammenstricken"),
    (re.compile(r"(?<!\w)(?P<short>zus\.\sstr)(?=\.(?:\s*\Z|\s[A-Z]))"), "zusammenstricken"),
    (re.compile(r"\bab\s\*\s(?P<short>wdh)(?=\.\s*\Z|\.\s[A-Z\u00c4\u00d6\u00dc])"), "wiederholen"),
    (re.compile(r"\bab\s\*\s(?P<short>wdh\.)(?=\s[a-z\u00e4\u00f6\u00fc]|[,;])"), "wiederholen"),
    (re.compile(r"[,;]\s(?P<short>wdh)(?=\.\s*\Z|\.\s[A-Z\u00c4\u00d6\u00dc])"), "wiederholen"),
    (re.compile(r"[,;]\s(?P<short>wdh\.)(?=\s[a-z\u00e4\u00f6\u00fc]|[,;])"), "wiederholen"),
)


def _of_two_stitches(pattern: re.Pattern[str], text: str) -> bool:
    return len({match["stitch"].lower() for match in pattern.finditer(text)}) > 1


def one_stitch(text: str) -> Iterator[tuple[int, int, str]]:
    """German "1 fM" as "eine feste Masche", for the step that reads numbers."""
    if _of_two_stitches(_GEHAEKELT, text):
        for match in _ONE_STITCH.finditer(text):
            yield *match.span("all"), _ONE[match["stitch"]]


def stitches(text: str, language: str) -> Iterator[tuple[int, int, str]]:
    """Each stitch's short form, as its start, end and words, where `text` is a pattern's."""
    if language == "en":
        rules = _ENGLISH if _KNITTED.search(text) and _A_ROW.search(text) else ()
        rules = rules or (_CROCHET if _of_two_stitches(_CROCHETED, text) else ())
    else:
        rules = _GERMAN if _GESTRICKT.search(text) else ()
        rules += _HAEKELN if _of_two_stitches(_GEHAEKELT, text) else ()
    for pattern, words in rules:
        for match in pattern.finditer(text):
            yield *match.span("short"), words
