"""Short forms of courts, kitchens, matches, clinics and journeys (#3059): "$310mm", "123 N. Main
St.", "dep. FRA 10:15", "c/o SOB"; German "180 \u00b0C O/U", "von Gl. 7", "um 9 h c. t.". Each is
read only where the words beside it settle it."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.fraction_units import IN_A_BOWL
from sci2audio.textprep.notation import Candidate
from sci2audio.textprep.stitches import one_stitch

Rule = tuple[re.Pattern[str], str]

_FREE = r"(?<![\w./-])"
_GOES_ON = r"(?=\s[a-z\u00e4\u00f6\u00fc(\d=]|[,;:)])"
_ENDS = r"(?=\.(?:\s*\Z|\s[A-Z\u00c4\u00d6\u00dc\[]))"


def _days_and_hours(one: str, more: str, hour: str, hours: str) -> Iterator[Rule]:
    """ "3d 4h", as "1h 45m" is read; "3d" alone may be "3D" (#3103)."""
    after = r"(?=\s\d{1,2}\s?(?:h|hrs?|hours?|Std\.)(?!\w))"
    yield re.compile(rf"(?<![\w.,/-])1(?P<short>d){after}"), one
    yield re.compile(rf"(?<![\w.,/-])(?!1d)\d{{1,3}}(?P<short>d){after}"), more
    before = rf"(?<![\w.,/-])\d{{1,3}}(?:d|{one}|{more})\s"
    yield re.compile(rf"{before}1(?P<short>h)(?!\w)"), hour
    yield re.compile(rf"{before}(?!1h)\d{{1,2}}(?P<short>h)(?!\w)"), hours


def _shortened(before: str, short: str, words: str, after: str = _GOES_ON) -> Iterator[Rule]:
    """A short form with its full stop inside a sentence, and without it where one ends."""
    yield re.compile(rf"{before}(?P<short>{short}\.){after}"), words
    yield re.compile(rf"{before}(?P<short>{short}){_ENDS}"), words


_SUIT = r"\b(?:[Tt]he|[Aa]n?|[Hh]is|[Hh]er|[Tt]heir|[Aa]mended|[Vv]erified|and)\s"
_FILED = (
    r"(?=\s(?:to|for|in|of|was|were|is|and|with|filed|moved|argued|opposed|opposes"
    r"|denied|denies|granted"
    r"|appealed|testified|claims?|alleges?|did|had|has)(?!\w)|[,;:)])"
)
_MOVED = (
    r"(?=\s(?:to\s(?:dismiss|compel|strike|suppress|stay|quash|vacate|amend|intervene|transfer"
    r"|remand|seal|reconsider|exclude|certify)|for\s(?:summary|reconsideration|leave|a\snew"
    r"|sanctions|judgment|recusal|class)|in\slimine|was\s(?:denied|granted|filed|heard))(?!\w))"
)
_PATIENT = (
    r"(?:\b(?:[Pp]t\.?|[Pp]atient|y/?o|yo|year-old|[Hh]x|[Ff]emale|[Mm]ale|woman|man|M"
    r"|F)(?!\w)[^.;\n]{0,60}\s)"
)
_YEARS_OLD = r"\b\d{1,3}(?:-|\s)?(?:y/?o|y(?:ea)?r-old)\s"
_A_CLAUSE = r"[,;]|\.(?:\s*\Z|\s[A-Z])|\s(?:who|was|is|presented|presents|admitted)(?!\w)"
# "13,000 rpm (4 \u00b0C, 10')" (#3115)
_SPUN = r"\d\s?\u00b0C(?:,|\sfor|\sf\u00fcr)\s\d{1,3}(?<!\D1)"
_SCORED = r"\d[\u2013-]\d+\s"
_TAKEN_OFTEN = r"(?:[qbt]\.?\s?[di]\.?\s?[d.]?|q\.?\s?\d|daily|prn|p\.r\.n\.|once|twice)(?!\w)"
_TAKEN_AS = rf"(?:[Pp]\.?[Oo]\.?(?!\w)|{_TAKEN_OFTEN})"
_AIRPORT = r"(?:[A-Z]{3}|[A-Z][a-z]+(?:\s[A-Z][a-z]+)?)"

ENGLISH: tuple[Rule, ...] = (
    *_shortened(_SUIT, "[Cc]ompl", "complaint", _FILED),
    *_shortened(_SUIT, "[Mm]ot", "motion", _MOVED),
    *_shortened(_SUIT, "[Dd]eft", "defendant", _FILED),
    *_shortened(_SUIT, "[Dd]efts", "defendants", _FILED),
    *_shortened(_SUIT, "[Pp]l(?:tf|ff)", "plaintiff", _FILED),
    *_shortened(_SUIT, "[Pp]l(?:tf|ff)s", "plaintiffs", _FILED),
    (re.compile(rf"{_SCORED}at\s(?P<short>HT)(?!\w)"), "half-time"),
    # "1 tab p.o. b.i.d." (#3115)
    (re.compile(rf"(?<![\w.,])1\s(?P<short>tab)(?=\s{_TAKEN_AS})"), "tablet"),
    (re.compile(rf"(?<![\w.])(?!1\s)\d{{1,2}}\s(?P<short>tabs?)(?=\s{_TAKEN_AS})"), "tablets"),
    (
        re.compile(rf"\d\s(?:tab|cap)s?\.?\s(?P<short>[Pp]\.?[Oo]\.?)(?=\s{_TAKEN_OFTEN})"),
        "by mouth",
    ),
    (re.compile(rf"{_SCORED}at\s(?P<short>FT)(?!\w)"), "full-time"),
    (re.compile(r"(?<=\()(?P<short>QF)(?=:\s\d)"), "quarter-final"),
    (re.compile(r"(?<=\()(?P<short>SF)(?=:\s\d)"), "semi-final"),
    (re.compile(rf"{_YEARS_OLD}(?P<short>M)(?=\sw(?:/|ith\s)|{_A_CLAUSE})"), "male"),
    (re.compile(rf"{_YEARS_OLD}(?P<short>F)(?=\sw(?:/|ith\s)|{_A_CLAUSE})"), "female"),
    (
        re.compile(
            r"(?:Sp|S[ap])O(?:2|\u2082)\s(?:was\s|of\s)?\d{2,3}\s?%\son\s(?P<short>RA)(?!\w)"
        ),
        "room air",
    ),
    (
        re.compile(
            r"\d\s?(?:mg|mcg|g|mL|units?|tabs?)\s(?:PO|by\smouth|orally|IV|SC"
            r"|IM)\s(?P<short>BID)(?!\w)"
        ),
        "twice a day",
    ),
    (
        re.compile(
            r"\d\s?(?:mg|mcg|g|mL|units?|tabs?)\s(?:PO|by\smouth|orally|IV|SC"
            r"|IM)\s(?P<short>TID)(?!\w)"
        ),
        "three times a day",
    ),
    (
        re.compile(
            r"\d\s?(?:mg|mcg|g|mL|units?|tabs?)\s(?:PO|by\smouth|orally|IV|SC"
            r"|IM)\s(?P<short>QID)(?!\w)"
        ),
        "four times a day",
    ),
    *_shortened(
        r"\b(?:[Tt]he|[Aa]t|[Ee]vening|[Mm]orning|[Mm]emorial|[Cc]hurch)\s", "svc", "service"
    ),
    (re.compile(r"\bclosed\s(?:on\s)?(?P<short>Sun\.)(?!\w)"), "Sunday"),
    *_shortened(
        r"\b(?:Sun(?:days?|\.)|Sat(?:urdays?|\.)|public|bank|federal|and)\s(?:&\s|and\s)?",
        "hols",
        "holidays",
    ),
    (re.compile(rf"{_FREE}(?P<short>Bldg\.\s)(?=(?:[A-Z]|\d{{1,4}})(?!\w))"), "Building "),
    (
        re.compile(rf"{_FREE}(?P<short>arr\.\s)(?=(?:{_AIRPORT}\s)?(?:at\s)?\d{{1,2}}:\d\d)"),
        "arriving ",
    ),
    (
        re.compile(rf"{_FREE}(?P<short>Arr\.\s)(?=(?:{_AIRPORT}\s)?(?:at\s)?\d{{1,2}}:\d\d)"),
        "Arriving ",
    ),
    (
        re.compile(rf"{_FREE}(?P<short>dep\.\s)(?=(?:{_AIRPORT}\s)?(?:at\s)?\d{{1,2}}:\d\d)"),
        "departing ",
    ),
    (
        re.compile(rf"{_FREE}(?P<short>Dep\.\s)(?=(?:{_AIRPORT}\s)?(?:at\s)?\d{{1,2}}:\d\d)"),
        "Departing ",
    ),
    (re.compile(rf"{_FREE}(?P<short>Tel\.)(?=\s?[+(\d])"), "Telephone"),
    (re.compile(r"\bmpg\scity(?P<short>/)(?=\d+\smpg)"), " and "),
    (
        re.compile(r"\d\s(?P<short>mpg)(?=\s(?:hwy|highway|city|combined)(?!\w))"),
        "miles per gallon",
    ),
    (re.compile(r"\bmpg\s(?P<short>hwy\.?)(?=[,;)]|\s[a-z]|\.?\s*\Z)"), "highway"),
    *_shortened(
        r"\b(?:of|for|in|no|heavy|light|annual|total|mm|in\.)\s", "precip", "precipitation"
    ),
    (re.compile(r"\d(?:st|nd|rd|th)\s(?P<short>Mar\.\sRegt\.)"), "Marine Regiment"),
    (re.compile(r"\d(?:st|nd|rd|th)\s(?P<short>Mar\.\sDiv\.)"), "Marine Division"),
    (
        re.compile(
            r"\bp(?:p\.|ages)\s[\d\u2013-]+(?:,\s\d+"
            r"(?:[\u2013-]\d+)?)*,\s\d+(?P<short>f\.)(?=\s*\Z|[,;)])"
        ),
        " and following",
    ),
)

_SENAT = (
    r"(?:[A-Z\u00c4\u00d6\u00dc]{2,}[A-Za-z]*|h\.\s?M\.|noch|wohl|etwa|aber|insoweit"
    r"|[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]+"
    r"(?:/[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]+)?,)"
)
_HEAT = r"\d\s?\u00b0(?:\s?C)?\s\(?"
_TRAIN = r"\b(?:\w*[Zz]\u00fcge?|ICE|IC|EC|RE|RB|S-Bahn|Bahnhof|Bf\.|Hbf\.?|Uhr|Min\.|Abf\w*)(?!\w)"

GERMAN: tuple[Rule, ...] = (
    (
        re.compile(r"\bheir\.[^;\n]{0,60}(?P<short>verst\.)(?=\s(?:am\s\d|im\s|um\s|\d{4}))"),
        "verstarb",
    ),
    (
        re.compile(r"(?<!heir)\.?(?<![\w.])(?P<short>verst\.)(?=\s(?:am\s\d|im\s|um\s|\d{4}))"),
        "verstorben",
    ),
    (
        re.compile(
            r"(?:\bRn\.|\bRz\.|\bRdnr\.|\bRandnummer|\bRandziffer)\s\d+(?P<short>\sf\.)(?=;|,|\))"
        ),
        " folgende",
    ),
    (re.compile(rf"(?<=;\s)(?P<short>a\.\s?A\.\s)(?={_SENAT})"), "anderer Ansicht "),
    (
        re.compile(r"\b[Dd]ie\s(?P<short>StA)(?=\s[a-z\u00e4\u00f6\u00fc\d(=]|[,;)])"),
        "Staatsanwaltschaft",
    ),
    *_shortened(
        r"\b(?:erhob|erhebt|erhoben|zur|die|der)\s",
        "Ankl",
        "Anklage",
        r"(?=\s(?:wegen|wg\.|gegen|gem\.|gem\u00e4\u00df|nach|und|in|zu)(?!\w)|[,;:)])",
    ),
    (
        re.compile(rf"{_HEAT}(?P<short>O(?:/|-/|\.\s?u\.\s?|\+)U(?:-?[Hh]itze)?)(?!\w)"),
        "Ober- und Unterhitze",
    ),
    *_shortened(r"\b[Pp]ro\s", "Port", "Portion"),
    (re.compile(r"\bkcal[^.;]{0,30}\d\s?g\s(?P<short>E)(?=[,;)]|\s(?:und|,))"), "Eiwei\u00df"),
    (re.compile(r"\bkcal[^.;]{0,40}\d\s?g\s(?P<short>F)(?=[,;)]|\s(?:und|,))"), "Fett"),
    (re.compile(r"\bkcal[^.;]{0,50}\d\s?g\s(?P<short>KH)(?!\w)"), "Kohlenhydrate"),
    *_shortened(
        r"\b(?:[Ii]m|[Dd]em|[Dd]er|[Zz]um|[Dd]en|[Nn]ach\sdem|[Vv]or\sdem)\s",
        "Gottesd",
        "Gottesdienst",
    ),
    (re.compile(r"\b\d{1,2}\.\s(?P<short>Sz\.)(?!\w)"), "Szene"),
    (
        re.compile(
            r"\b(?:[Ii]n|[Aa]b|[Bb]is|[Vv]on|[Zz]u)\s(?P<short>T\.)"
            r"(?=\s\d{1,3}(?:\s(?:von|nach|bis|in|setzt|beginnt|steht|erklingt"
            r"|moduliert)|[,;)]|[\u2013-]\d))"
        ),
        "Takt",
    ),
    (
        re.compile(rf"{_FREE}(?P<short>Abfl\.\s)(?=(?:{_AIRPORT}\s)?(?:um\s)?\d{{1,2}}[:.]\d\d)"),
        "Abflug ",
    ),
    (
        re.compile(rf"{_FREE}(?P<short>Abf\.\s)(?=(?:{_AIRPORT}\s)?(?:um\s)?\d{{1,2}}[:.]\d\d)"),
        "Abfahrt ",
    ),
    (
        re.compile(rf"{_FREE}(?P<short>Ank\.\s)(?=(?:{_AIRPORT}\s)?(?:um\s)?\d{{1,2}}[:.]\d\d)"),
        "Ankunft ",
    ),
    *_shortened(r"\bUhr\s\(?", "Ortsz", "Ortszeit", r"(?=\s[a-z\u00e4\u00f6\u00fc(\d]|[,;:)])"),
    (re.compile(rf"{_FREE}(?P<short>Flugst\.\s)(?=[A-Z]?\d)"), "Flugsteig "),
    (re.compile(r"(?<![\w.])(?P<short>So\.)(?=\s(?:u\.|und|&)\sFeiert)"), "Sonntag"),
    *_shortened(r"\b(?:u\.|und|&|an|[Ss]onn-\sund|gesetzl\.)\s", "Feiert", "Feiertag"),
    (
        re.compile(rf"{_FREE}(?P<short>Geogr\.\s)(?=(?:Lage|Breite|L\u00e4nge)(?!\w))"),
        "Geografische ",
    ),
    (
        re.compile(rf"{_FREE}(?P<short>geogr\.\s)(?=(?:Lage|Breite|L\u00e4nge)(?!\w))"),
        "geografische ",
    ),
    (re.compile(r"\bWind\s(?:aus\s)?(?P<short>NW)(?=\s\d|[,;])"), "Nordwest"),
    (re.compile(r"\bWind\s(?:aus\s)?(?P<short>SW)(?=\s\d|[,;])"), "S\u00fcdwest"),
    (re.compile(r"\bWind\s(?:aus\s)?(?P<short>NO)(?=\s\d|[,;])"), "Nordost"),
    (re.compile(r"\bWind\s(?:aus\s)?(?P<short>SO)(?=\s\d|[,;])"), "S\u00fcdost"),
    (re.compile(rf"{_FREE}(?P<short>Tiefstw\.)(?!\w)"), "Tiefstwert"),
    (re.compile(rf"{_FREE}(?P<short>H\u00f6chstw\.)(?!\w)"), "H\u00f6chstwert"),
    (re.compile(rf"{_FREE}(?P<short>Regenwahrsch\.)(?!\w)"), "Regenwahrscheinlichkeit"),
    (re.compile(rf"{_FREE}(?P<short>Zi\.)(?=\s\d)"), "Zimmer"),
    (
        re.compile(
            r"\b(?:EG|OG|DG|UG|Erdgeschoss|Obergeschoss"
            r"|Dachgeschoss)\s(?P<short>li\.)(?=[,;)]|\s[a-z\d(])"
        ),
        "links",
    ),
    (
        re.compile(
            r"\b(?:EG|OG|DG|UG|Erdgeschoss|Obergeschoss"
            r"|Dachgeschoss)\s(?P<short>re\.)(?=[,;)]|\s[a-z\d(])"
        ),
        "rechts",
    ),
    (re.compile(rf"{_FREE}(?P<short>Kaltm\.)(?=:?\s\d)"), "Kaltmiete"),
    (re.compile(rf"{_FREE}(?P<short>Warmm\.)(?=:?\s\d)"), "Warmmiete"),
    (
        re.compile(
            r"\b(?:Rendite|Zins(?:en|s\u00e4tze|satz)?|Spread|Kupon"
            r"|Leitzins)\b[^;\n]{0,80}\d\s(?P<short>BP)(?!\w)"
        ),
        "Basispunkte",
    ),
    *_shortened(
        r"\b(?:\d+-j\w*\.?|[Dd]eutsche[rn]?|[Dd]ie|[Dd]er)\s", "Bundesanl", "Bundesanleihen"
    ),
    (
        re.compile(r"(?:\A|(?<=[.;(]\s)|(?<=\())(?P<short>Ps)(?=\s\d{1,3}(?:,\s?\d+|[;.)]))"),
        "Psalm",
    ),
    (re.compile(r"\d\s(?:h|Uhr)\s(?P<short>c\.\s?t\.)(?!\w)"), "cum tempore"),
)

# read before the word list, whose reading would win
_RATES = (("yr", "year"), ("hr", "hour"), ("min", "minute"), ("day", "day"), ("sec", "second"))
# "inv. no. 7 is due" is an invoice's
_TO_PAY = r"[^;\n]{0,40}\b(?:due|paid|unpaid|overdue|payable|billed|payment)\b"
_LATER = r"(?:Cir|Sess|Dist|Dep|ed|ser|Div|Cong|Inf|Cav|Regt|Ave|St)\."
_COURT = r"\d(?:st|nd|rd|th|d)\s"


def _keys(names: dict[str, str]) -> tuple[Rule, ...]:
    """The signs on a Mac's keys: "\u2318S", "\u2318\u21e7P", "the \u2318 key" (#3110)."""
    signs = "\u2318\u21e7\u2325\u2303"
    return tuple(
        rule
        for sign, name in names.items()
        for rule in (
            (
                re.compile(
                    rf"(?<!\w)(?<![A-Z]\s)(?P<short>{sign}\s?\+?\s?)(?=[{signs}A-Z\d](?![a-z]))"
                ),
                f"{name} ",
            ),
            (re.compile(rf"(?<![\w{signs}])(?P<short>{sign})(?=[\s.,;:)-]|\Z)"), name),
        )
    )


CERTAIN_ENGLISH: tuple[Rule, ...] = (
    (re.compile(rf"{_SPUN}(?P<short>['\u2032\u2019])(?=[);,]|\.(?:\s|\Z)|\s[a-z])"), " minutes"),
    # sports, roads, hours, letters and adverts (#3111)
    (
        re.compile(
            r"(?<=\d)(?P<short>-pt)(?=\s(?:shots?|shooters?|shooting|lines?|range|game|percentage"
            r"|field|attempts?|play)(?!\w))"
        ),
        "-point",
    ),
    (
        re.compile(
            r"\b(?:hit|hits|hitting|batted|batting)\s(?:\.?\d{1,3}\s(?:with\s|and\s)?){1,3}(?P<short>HRs?)(?!\w)"
        ),
        "home runs",
    ),
    *(
        (
            re.compile(
                rf"\b(?:[Tt]urn|[Kk]eep|[Bb]ear|[Vv]eer|[Tt]hen|[Gg]o)\s(?P<short>{side})"
                r"(?=[.,;]?(?:\s(?:at|on|onto|after|and|then|past)(?!\w)|\s*\Z))"
            ),
            word,
        )
        for side, word in (("L", "left"), ("R", "right"))
    ),
    *(
        rule
        for days, words in (
            *(("M[-\u2013]F", "Monday to Friday"), ("M[-\u2013]Th", "Monday to Thursday")),
            *(("M[-\u2013]Sa?", "Monday to Saturday"), ("Tu[-\u2013]Th", "Tuesday to Thursday")),
            *(("Tu[-\u2013]F", "Tuesday to Friday"), ("Tu[-\u2013]Sa?", "Tuesday to Saturday")),
            *(("Sa[-\u2013]Su", "Saturday to Sunday"), ("MWF", "Monday, Wednesday, Friday")),
            ("Tu/Th", "Tuesday and Thursday"),
        )
        for rule in (
            (
                re.compile(
                    rf"(?<![\w.])(?P<short>{days})(?=:?,?\s(?:from\s)?\d{{1,2}}(?::\d\d)?\s?"
                    r"(?:[ap]\.?m\.?)?\s?(?:[\u2013-]|to\s)\s?\d)"
                ),
                words,
            ),
            # "10-4": the hours, which fall
            (
                re.compile(
                    rf"(?<![\w.]){days}:?,?\s\d{{1,2}}(?P<short>[-\u2013])(?=\d{{1,2}}(?![\w:]))"
                ),
                " to ",
            ),
        )
    ),
    (
        re.compile(
            r"\d\s?(?P<short>a)(?=(?:\s[ECMP][SD]?T|\s?[-\u2013]\s?\d{1,2}(?::\d\d)?p)(?!\w))"
        ),
        " a.m.",
    ),
    (re.compile(r"\d:\d\d(?P<short>p)(?=\s[ECMP][SD]?T(?!\w))"), " p.m."),
    (re.compile(r"\da\s?[-\u2013]\s?\d{1,2}(?::\d\d)?(?P<short>p)(?=\.?(?:\s|\Z))"), " p.m."),
    (re.compile(r"\da(?P<short>\s?[-\u2013]\s?)(?=\d{1,2}(?::\d\d)?p(?!\w))"), " to "),
    (re.compile(r"(?<![\w.])(?P<short>Ext\.)(?=\s\d{2,5}(?!\d))"), "Extension"),
    (re.compile(r"(?<![\w.])(?P<short>ext\.)(?=\s\d{2,5}(?!\d))"), "extension"),
    (re.compile(r"(?:\A|\n)(?P<short>Encl\.)(?=:)"), "Enclosures"),
    (
        re.compile(
            r"(?<![\w.])1\s(?P<short>BR)(?=\s(?:apt|apartment|flat|condo|house|unit)(?!\w))"
        ),
        "bedroom",
    ),
    (re.compile(r"\bBR\s(?P<short>apt\.)(?=,|\s[a-z])"), "apartment"),
    (re.compile(r"(?<![\w.])(?P<short>Ref\.)(?=\sreq(?:['\u2019]d|uired))"), "References"),
    (re.compile(r"(?<!\w)(?P<short>req['\u2019]d)(?!\w)"), "required"),
    (re.compile(r"(?<=\+\s)(?P<short>util(?=\.\s*(?:\Z|[A-Z]))|util\.)(?!\w)"), "utilities"),
    *(
        (re.compile(rf"\b(?:[Tt]he|an?)\s(?P<short>{pair})(?=\s(?:rate|exchange|pair))"), words)
        for pair, words in (("\u20ac/\\$", "euro-dollar"), ("\u00a3/\\$", "pound-dollar"))
    ),
    *_keys(
        {
            **{"\u2318": "Command", "\u21e7": "Shift", "\u2325": "Option", "\u2303": "Control"},
            **{
                "\u21b5": "Enter",
                "\u23ce": "Return",
                "\u232b": "Delete",
                "\u21e5": "Tab",
                "\u238b": "Escape",
            },
        }
    ),
    (
        re.compile(
            r"(?<!\w)(?P<short>Cmd)(?=\s?[+-]\s?(?:[A-Z\d](?!\w)|Shift|Opt|Alt|Ctrl|Control|Option|Tab|Space|Enter)|\skey)"
        ),
        "Command",
    ),
    (
        re.compile(r"(?:\b(?:[Pp]ress|[Hh]it)\s(?:[^.!?\n]{0,40}\s)?|\+\s?)(?P<short>Esc)(?!\w)"),
        "Escape",
    ),
    (re.compile(r"(?<!\w)(?P<short>Esc)(?=\skey)"), "Escape"),
    (re.compile(r"(?<!\w)(?P<short>PgUp)(?!\w)"), "Page Up"),
    (re.compile(r"(?<!\w)(?P<short>PgDn)(?!\w)"), "Page Down"),
    # a model's penalty, an antibody, a drip and a note on a patient (#3108)
    (
        re.compile(
            r"(?<!\w)(?:L[12]|weight|ridge|lasso|entropy)\s(?P<short>reg\.(?=\s[a-z]|[,;)])|reg(?=\.\s*\Z|\.\s[A-Z]))"
        ),
        "regularization",
    ),
    (re.compile(r"\b[Aa]nti-[\w-]+\s(?P<short>Ab)(?!\w)"), "antibody"),
    (re.compile(r"\b[Aa]nti-[\w-]+\s(?P<short>Abs)(?!\w)"), "antibodies"),
    (re.compile(r"(?<=\d\s)(?P<short>cc/hr?)(?!\w)"), "cubic centimetres per hour"),
    (
        re.compile(
            r"(?<=\d\s)(?P<short>cc)(?![\w/])"
            r"(?:(?<=(?<![\d.,])1\scc)|(?=\s(?:engine|motor|bike|motorcycle|scooter|syringe|model|class)(?!\w)))"
        ),
        "cubic centimetre",
    ),
    (re.compile(r"(?<=\d\s)(?<!(?<!\d)1\s)(?P<short>cc)(?![\w/])"), "cubic centimetres"),
    (
        re.compile(
            r"(?:\A|[.!?]\s)(?P<short>Pt\.\s)(?=(?:NPO|is|was|has|had|reports?|reported|denies|denied|states"
            r"|stated|c/o|presents?|presented|complains?|w/|seen|tolerated)(?!\w))"
        ),
        "Patient ",
    ),
    # tides, a pint, an income statement, a reign and a formula of degrees (#3107)
    (re.compile(r"(?<!\w)(?P<short>HW)(?=:?\s\d\d?:\d\d(?!\d))"), "high water"),
    (re.compile(r"(?<!\w)(?P<short>LW)(?=:?\s\d\d?:\d\d(?!\d))"), "low water"),
    (re.compile(r"(?<![\d.,/])1(?:/2|\shalf)\s(?P<short>pt\.)(?=\s[a-z(]|[,;)])"), "pint"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Rev\.)(?=\s(?:grew|rose|fell|was|were|declined|increased|decreased|growth|up|down|of\s[$\u20ac\u00a3])(?!\w))"
        ),
        "Revenue",
    ),
    (
        re.compile(
            r"\b(?:[IVX]{1,6}|the\s[A-Z][a-z]+)\s(?P<short>r\.)(?=\s\d{3,4}[\u2013-]\d{2,4})"
        ),
        "reigned",
    ),
    (re.compile(r"\bpp?\.\s\d+\sff?\.,\s(?P<short>n\.)(?=\s\d)"), "note"),
    (re.compile(r"\bpages?\s\d+\sand\sfollowing,\s(?P<short>n\.)(?=\s\d)"), "note"),
    (
        re.compile(r"\u00b0[CF]\s(?P<short>=)(?=\s(?:\(?\d[\d.]*\s?[\u00d7*]\s)?\(?\u00b0[CF])"),
        "equals",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>3\s?sg)(?=\s(?:pres|past|pret|perf|fut|aor|impf|ind)\b)"),
        "third person singular",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>3\s?pl)(?=\s(?:pres|past|pret|perf|fut|aor|impf|ind)\b)"),
        "third person plural",
    ),
    # "TID x 10 d": how often a dose is taken, before how long (#3104)
    *(
        (
            re.compile(
                rf"(?<!\w)(?P<short>{short})(?=\s(?:[\u00d7x]|for)\s?\d+\s?(?:days?|d|weeks?|wks?|months?)(?!\w))"
            ),
            words,
        )
        for short, words in (
            ("BID", "twice a day"),
            ("TID", "three times a day"),
            ("QID", "four times a day"),
        )
    ),
    # a clinic, a court, a road, an oven, a score and a note (#3104)
    (
        re.compile(
            r"\b\d{1,3}(?:-|\s)?(?:y/?o|year-old)\s(?:M|F|male|female)\s(?P<short>w/)(?=\s)"
        ),
        "with",
    ),
    (re.compile(r"(?<![\w/])(?P<short>w/)(?=\sh/o\s)"), "with"),
    (re.compile(r"(?<![\w/])(?P<short>s/p)(?=\s[A-Za-z])"), "status post"),
    (re.compile(r"(?<![\w/])(?P<short>r/o)(?=\s[A-Za-z])"), "rule out"),
    (
        re.compile(
            r"\b(?:r/o|rule\sout|hip|wrist|rib|femur|ankle|skull|clavicle|humerus|tibia|tibial|radius"
            r"|vertebral|pelvic|pathologic|stress)\s(?P<short>fx)(?![\w(])"
        ),
        "fracture",
    ),
    (re.compile(r"(?<=\d\s)(?P<short>vpd)(?!\w)"), "vehicles per day"),
    (re.compile(r"(?<![\w/])(?P<short>d/b/a)(?=\s[A-Z\"\u201c])"), "doing business as"),
    (re.compile(r"(?<![\w/])(?P<short>a/k/a)(?=\s[A-Z\"\u201c])"), "also known as"),
    (re.compile(r"(?<![\w/])(?P<short>f/k/a)(?=\s[A-Z\"\u201c])"), "formerly known as"),
    (re.compile(r"\bslip\s(?P<short>op\.)(?=\sat\s\d|[,;)])"), "opinion"),
    (re.compile(r"\d\s(?P<short>mvts\.(?=\s[a-z]|[,;)])|mvts(?!\w))"), "movements"),
    (
        re.compile(
            r"(?:(?<=\d\u00b0C)|(?<=\d\u00b0F)|(?<=\d\s\u00b0C))(?P<short>/)(?=\d{3}\s?\u00b0?[CF](?!\w))"
        ),
        ", ",
    ),
    *(
        (
            re.compile(rf"\d(?:\u00b0F|\u00b0C|F|C|\sfan)(?P<short>/{printed}\s)(?=\d(?!\d|/))"),
            words,
        )
        for printed, words in (("gas", ", gas mark "), ("gas mark", ", gas mark "))
    ),
    (re.compile(r"(?<!\w)(?P<short>\u2669\.\s?=\s?)(?=\d)"), "dotted quarter note equals "),
    (re.compile(r"\d(?:\+|\splus)\s(?P<short>GB)(?![\w/])"), "gigabytes"),
    (re.compile(r"\d(?:\+|\splus)\s(?P<short>TB)(?![\w/])"), "terabytes"),
    # rates, a size in inches, a coin, a museum's number, a plant and seconds (#3099)
    *(
        (
            re.compile(
                rf"(?:(?<=\bBTU)|(?<=\bBtu)|(?<=\bpp[mbt])|(?<=\bcfu)|(?<=\bCFU))"
                rf"(?P<short>/{short}\.)(?=\s[a-z(\[]|[,;:)])"
            ),
            f" per {one}",
        )
        for short, one in _RATES
    ),
    *(
        (
            re.compile(
                rf"(?:(?<=\bBTU)|(?<=\bBtu)|(?<=\bpp[mbt])|(?<=\bcfu)|(?<=\bCFU))"
                rf"(?P<short>/{short})(?![\w/^\u00b2\u00b3\u207a\u207b-])"
            ),
            f" per {one}",
        )
        for short, one in _RATES
    ),
    *(
        (
            re.compile(rf"(?<=\d\s)(?P<short>in\./{short})(?![\w/^\u00b2\u00b3\u207a\u207b-])"),
            f"inches per {one}",
        )
        for short, one in _RATES
    ),
    (
        re.compile(
            r"(?<=\d\s)(?P<short>in\.)(?=\s\(\d[\d.,]*(?:\s(?:\u00d7|x|by)\s\d[\d.]*)?"
            r"\s?(?:[cm]?m|(?:centi|milli)?met(?:re|er)s?)\))"
        ),
        "inches",
    ),
    (re.compile(r"(?<=\d\s)(?P<short>cfs)(?![\w/-]|\.\w)"), "cubic feet per second"),
    *_days_and_hours(" day", " days", " hour", " hours"),
    # "Acer sp. indet.": the stop goes before a small letter, a comma or a bracket
    *(
        (
            re.compile(rf"(?<![\w.])(?P<short>{short}\.\s?indet(?:\.(?=\s[a-z(]|[,;:)])|(?=\.)))"),
            f"{words} indeterminate",
        )
        for short, words in ((r"gen\.\set\ssp", "genus and species"), ("sp", "species"))
    ),
    # "9 st 4 lb", "weighs 13 st", "3\u20132 a.e.t.", "1.5T parameters" (#3103); "the 1st 4 lb bag"
    (
        re.compile(
            r"(?<![\w.,/])(?:\d{1,2}(?=\s)|\d?[02-9]|11)(?P<short>\s?st\.?\s)"
            r"(?=\d{1,2}(?:\.\d)?\s?(?:lbs?|pounds?)(?!\w))"
        ),
        " stone ",
    ),
    (
        re.compile(
            r"\b(?:weigh(?:s|ed|ing|t)?|lost|gained)\s(?:(?:about|around|only|nearly|over|under|almost"
            r"|just|was|of|is|at)\s){0,2}\d{1,2}(?:\.\d|\u00bd)?(?P<short>\sst\.(?=\s[a-z])|\sst)(?!\w)"
        ),
        " stone",
    ),
    (
        re.compile(
            r"\d(?:\s?[-\u2013]\s?|\sto\s)\d\s\(?(?P<short>a\.e\.t\.(?=\s[a-z(]|[,;:)])|a\.e\.t(?=\.)"
            r"|aet|AET)(?!\w)"
        ),
        "after extra time",
    ),
    (
        re.compile(
            r"(?<![\w.,/])\d{1,3}(?:\.\d+)?(?P<short>T)"
            r"(?=[ -](?:param(?:eter)?s?|tokens?|weights)(?!\w))"
        ),
        " trillion",
    ),
    (re.compile(r"(?<![\w.])(?P<short>obv\.)(?!\w)"), "obverse"),
    (re.compile(r"(?<![\w.])(?P<short>Obv\.)(?!\w)"), "Obverse"),
    (re.compile(r"\b[Oo]bv(?:\.|erse)[^()\n]{1,120}?(?P<short>(?<!\w)rev\.)(?!\w)"), "reverse"),
    (re.compile(r"\b[Oo]bv(?:\.|erse)[^()\n]{1,120}?(?P<short>(?<!\w)Rev\.)(?!\w)"), "Reverse"),
    (
        re.compile(rf"(?<![\w.])(?P<short>inv\.)(?=\s(?:no\.|number)\s(?!{_TO_PAY}))"),
        "inventory",
    ),
    (
        re.compile(rf"(?<![\w.])(?P<short>Inv\.)(?=\s(?:no\.|number)\s(?!{_TO_PAY}))"),
        "Inventory",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>fl\.\s)(?=(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)"
            r"(?:uary|ruary|ch|il|e|y|ust|tember|ober|ember)?(?:\sto\s|[\u2013/.,;-]|\s*\Z))"
        ),
        "flowering ",
    ),
    (
        re.compile(r"\b(?:[Tt]he|[Aa]nd|or|of|from|to)\s(?P<short>(?:subsp|ssp)\.)(?=\s[a-z]{3})"),
        "subspecies",
    ),
    # recipes, notes and catalogues (#3096)
    (
        re.compile(
            r"\b(?:[Rr]atio|proportion)s?\sof\s(?:M|F|males?|females?)(?P<short>:)(?=[MF](?!\w))"
        ),
        " to ",
    ),
    (re.compile(r"(?<![\w:])[MF](?P<short>:)(?=[MF]\sratio(?!\w))"), " to "),
    (re.compile(r"(?<![\d.,/])1\s(?P<short>pt\.)(?=\s[a-z(]|[,;)])"), "pint"),
    (re.compile(r"(?<![\d.,/])1\s(?P<short>qt\.)(?=\s[a-z(]|[,;)])"), "quart"),
    (re.compile(r"(?<![\d.,/])(?!1\s)\d[\d.]{0,4}\s(?P<short>qts?\.)(?=\s[a-z(]|[,;)])"), "quarts"),
    (
        re.compile(
            r"\b(?:esp\.|especially|see|See)\s(?P<short>n\.)(?=\s\d{1,3}(?![\w.,]\w|\s[=<>]))"
        ),
        "note",
    ),
    (re.compile(r"(?<![\w.])(?P<short>opp\.)(?=\s(?:p\.|page)\s?\d)"), "opposite"),
    (
        re.compile(r"(?<=[.;,(]\s)(?P<short>trans\.\s)(?=[A-Z]\.\s?(?:[A-Z]\.\s?)?[A-Z][a-z])"),
        "translated by ",
    ),
    (
        re.compile(
            r"(?:\A|(?<=[.;]\s))(?P<short>Trans\.\s)(?=[A-Z]\.\s?(?:[A-Z]\.\s?)?[A-Z][a-z])"
        ),
        "Translated by ",
    ),
    (
        re.compile(r"(?<=[.;,(]\s)(?P<short>ed\.\s)(?=[A-Z]\.\s?(?:[A-Z]\.\s?)?[A-Z][a-z])"),
        "edited by ",
    ),
    (
        re.compile(
            r"\d(?:\.\d)?\s?(?:[MBK]|million|billion|thousand|%)?(?:\sin\s\d{4})?\s\((?P<short>est\.)(?=\))"
        ),
        "estimated",
    ),
    (re.compile(r"(?<=\()(?P<short>min\.)(?=\s[$\u00a3\u20ac]\d)"), "minimum"),
    (re.compile(r"\bProf(?:\.|essor)\s(?P<short>em\.\s)(?=[A-Z])"), "emeritus "),
    # a child's age, soil and a library's shelf mark (#3095)
    (re.compile(r"\d\s(?:yrs?\.?|years?)\s\d{1,2}\s(?P<short>mos\.?)(?![\w-])"), "months"),
    (re.compile(r"(?i:\baged?\s)\d{1,2}\s(?P<short>mos\.?)(?![\w-])"), "months"),
    (re.compile(r"(?<=%\s)(?P<short>org\.\s)(?=[CNPS](?!\w))"), "organic "),
    (re.compile(r"(?<![\w.])(?P<short>Bodl\.\sLib\.)"), "Bodleian Library"),
    (re.compile(r"(?<![\w.])(?P<short>Brit\.\sLib\.)"), "British Library"),
    # grammar, history, sport and statistics (#3094)
    (
        re.compile(r"(?<![\w.])(?P<short>pres\.)(?=\s(?:indic|subj|imper|act|pass|part)\.)"),
        "present",
    ),
    (
        re.compile(r"\b(?:pres\.|imperf\.|perf\.|present|imperfect|perfect)\s(?P<short>indic\.)"),
        "indicative",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Rom\.\s)(?=(?:law|emperors?|army|numerals?|coins?|times|period|history"
            r"|Empire|Republic|Emperor|Britain|Law)(?!\w))"
        ),
        "Roman ",
    ),
    (re.compile(r"(?<=\()(?P<short>agg\.)(?=\s\d)"), "aggregate"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>c\.\s?v\.)(?=\s(?:(?:was|is|of|were|=|<)\s)?\d+(?:\.\d+)?\s?%)"
        ),
        "coefficient of variation",
    ),
    # "+0.4% q-o-q", "in Bk. II", "the vol. from 1523" (#3092)
    (re.compile(r"(?:(?<=\d%\s)|(?<=percent\s))(?P<short>q-o-q)(?!\w)"), "quarter over quarter"),
    (re.compile(r"(?<![\w.])(?P<short>Bk\.[ \u00a0])(?=[IVX]{1,6}(?!\w))"), "Book "),
    (re.compile(r"(?<![\w.])(?P<short>bk\.[ \u00a0])(?=(?:[ivx]{1,6}|[IVX]{1,6})(?!\w))"), "book "),
    (
        re.compile(
            r"\b(?:[Tt]he|[Tt]his|[Ee]ach|[Aa])\s(?:\w+\s)?(?P<short>vol\.)"
            r"(?=\s(?:from|of|is|was|by|in|on|contains|has|appeared|dates|covers)\s)"
        ),
        "volume",
    ),
    # "2d Cir.", "3d ed.": the ordinals of American courts and books (#3079)
    (re.compile(rf"(?<![\w.,/-])(?:\d*[02-9])?2(?P<short>d)(?=\s{_LATER})"), "nd"),
    (re.compile(rf"(?<![\w.,/-])(?:\d*[02-9])?3(?P<short>d)(?=\s{_LATER})"), "rd"),
    *(
        rule
        for short, words in (
            ("Sess", "Session"),
            ("Cir", "Circuit"),
            ("ed", "edition"),
            ("Ave", "Avenue"),
        )
        for rule in (
            (re.compile(rf"{_COURT}(?P<short>{short}\.){_GOES_ON}"), words),
            (re.compile(rf"{_COURT}(?P<short>{short}){_ENDS}"), words),
        )
    ),
    (re.compile(r"\d\s?k\s(?P<short>mi\.?)(?=[,;]|\s[a-z(]|\s*\Z)"), "miles"),
    # a letter of Paul's, no corollary: they have 16 and 13 chapters (#3081)
    (
        re.compile(
            r"(?<!Theorem\s)(?<!Thm\.\s)(?<!Lemma\s)(?<!Prop\.\s)(?<!Proposition\s)(?<!Section\s)"
            r"(?<!Chapter\s)(?<![\w.,-])[12]\s(?P<short>Cor\.)(?=\s(?:[1-9]|1[0-6])(?![\w:]|\.\d))"
        ),
        "Corinthians",
    ),
    (
        re.compile(
            r"(?:\b[12]\s(?:Cor|Tim|Thess|Pet)\.|\b(?:Corinthians|Timothy|Thessalonians|Peter))\s\d{1,2}"
            r"(?:,|;|\sand|,\sand)\s(?P<short>Rom\.)(?=\s\d)"
        ),
        "Romans",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Rom\.)(?=\s\d{1,2}(?:,|;|\sand|,\sand)\s[12]\s(?:Cor|Tim|Thess|Pet))"
        ),
        "Romans",
    ),
    (
        re.compile(
            r"\b[Bb]orn\s(?:c\.\s|ca\.\s|circa\s|in\s)?\d{3,4},\s(?P<short>d\.)(?=\s(?:c\.\s|ca\.\s)?\d{3,4}(?!\d))"
        ),
        "died",
    ),
    (
        re.compile(r"[$\u00a3\u20ac]\s?\d[\d,.]*k?\s(?P<short>OBO|obo|o\.b\.o\.)(?!\w)"),
        "or best offer",
    ),
    # a card's or a medicine's last month: "Exp. 03/27" (#3070)
    (
        re.compile(
            r"(?<![\w.])(?P<short>(?:Exp|EXP)\.?:?)(?=\s(?:0[1-9]|1[0-2])/(?:20)?[2-4]\d(?![\w/]))"
        ),
        "Expires",
    ),
    (re.compile(r"(?<![\w/])(?P<short>perf/(?:W(?:att)?|watt))(?!\w)"), "performance per watt"),
    (re.compile(r"(?<![\w/])(?P<short>perf/\$)(?!\w)"), "performance per dollar"),
    (re.compile(rf"{_PATIENT}(?P<short>c/o)(?=\s)"), "complaining of"),
)
# "Einladung z. Geburtstag", "Bericht z. Lage der Nation": the end of a noun tells its gender
_TO_THE = {
    "zum ": (
        "tag|fest|protokoll|gebrauch|zwecke?|thema|film|buch|antrag|vertrag|gesetz|schutz|preis"
        "|bahnhof|jubil\u00e4um|abschluss|abschied|abitur|ende|wechsel|teil|vergleich|verkauf"
        "|verzehr|mitnehmen|stand|text|bericht|einsatz|fr\u00fchst\u00fcck|essen|wohl|download"
        "|projekt|problem|unterricht|konzert|spiel|werk|roman|artikel|beitrag"
    ),
    "zur ": (
        "hochzeit|lage|rechnung|verf\u00fcgung|kenntnis|information|unterschrift|taufe"
        "|konfirmation|kommunion|geburt|er\u00f6ffnung|einf\u00fchrung|ansicht|anlage|frage|person"
        "|sache|geschichte|probe|miete|erinnerung|abholung|vorlage|wahl|sitzung|pr\u00fcfung"
        "|arbeit|schule|kirche|anmeldung|bestellung|reise|fahrt|ausstellung|theorie|studie|methode"
    ),
}
_DAY_SHORT = r"(?:Mo|Di|Mi|Do|Fr|Sa|So)(?:\.|(?=\s))"

# "Ein 54-j. Pat. mit art. Hypertonie", "bei einer 34-j. Pat. mit ven. Thrombose" (#3091)
_OF_AN_AGE = r"(?:\d{1,3}-?\s?(?:j\.|j\u00e4hr(?:ig\w*|\.))\s)"
_WARD = r"(?=\s[a-z\u00e4\u00f6\u00fc(\d]|[,;:)])"
_VESSELS = (
    r"(?=(?:Hypertonie|Hypertension|Hypotonie|Verschlusskrankheit|Embolie|Thrombose|Insuffizienz"
    r"|Thromboembolie|Blutung)(?!\w))"
)
# "mit 28 SuS", "den SuS", "von allen SuS"
_TO_PEOPLE = r"\b(?:[Dd]en|[Mm]it|[Vv]on|[Bb]ei|[Zz]u|[Aa]us)\s(?:\d+\s|(?:den|allen|vielen)\s)?"
_WITH_A = r"\b(?:[Mm]it|[Bb]ei|[Ee]iner|[Vv]on|[Uu]nter|[Zz]ur?|[Aa]n|[Aa]us)\s(?:\w+er\s)?"
_LAST_YEARS = {"J": "Vorjahr", "Q": "Vorquartal", "M": "Vormonat"}
_A_PLACE = r"(?:Ort|Dorf|Stadt|Siedlung|Weiler|Flecken|Name|Familie|Geschlecht)"
_EDITION = r"(?:(?:u\.|und)\s)?(?:\w+\.\s)?(?:Aufl|Ausg)(?:\.|age|abe)"
_NOMINATIVE = (
    r"\b(?:tr\u00e4gt|hat|ist|zahlt|muss|schuldet|haftet|unterliegt|kann|darf|soll|beantragt|r\u00fcgt|meint)"
    r"\s(?:auch\s|hier\s|nun\s)?der\s"
)
CERTAIN_GERMAN: tuple[Rule, ...] = (
    # a clinic's and a laboratory's notes (#3116)
    (
        re.compile(
            r"(?<![\w.])(?P<short>f\.)(?=\s\d{1,2}\s(?:d|h|min|Tg\.?|Tage|Wo\.|Wochen|Mon\.|Monate)(?!\w))"
        ),
        "f\u00fcr",
    ),
    (
        re.compile(r"(?<!\w)(?P<short>R\u00f6)(?=-(?:Thorax|Bild|Aufnahme|Kontrolle))"),
        "R\u00f6ntgen",
    ),
    (
        re.compile(r"\b(?:[Dd]ie|[Dd]er|[Dd]iese|[Ee]ine|[Jj]ede)\s(?P<short>Rk\.)(?=\s[a-z])"),
        "Reaktion",
    ),
    (re.compile(rf"{_SPUN}(?P<short>['\u2032\u2019])(?=[);,]|\.(?:\s|\Z)|\s[a-z])"), " Minuten"),
    (
        re.compile(r"\d\s(?P<short>Sp\.)(?=,?\s\d+\s(?:Pkt|Punkte|Tore|Siege|S\.))"),
        "Spiele",
    ),  # #3111
    *_keys(
        {
            **{"\u2318": "Befehl", "\u21e7": "Umschalt", "\u2325": "Option", "\u2303": "Control"},
            **{
                "\u21b5": "Enter",
                "\u23ce": "Enter",
                "\u232b": "L\u00f6schen",
                "\u21e5": "Tab",
                "\u238b": "Escape",
            },
        }
    ),
    (
        re.compile(
            r"(?<!\w)(?P<short>Cmd)(?=\s?[+-]\s?(?:[A-Z\d](?!\w)|Shift|Umschalt|Alt|Strg|Tab|Enter|Taste))"
        ),
        "Command",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Strg)(?![\w.])"), "Steuerung"),
    (
        re.compile(
            r"(?:\b[Dd]r\u00fccken?\s(?:[^.!?\n]{0,40}\s)?|\bTaste\s|\+\s?)(?P<short>Esc)(?!\w)"
        ),
        "Escape",
    ),
    (re.compile(r"(?<!\w)(?P<short>Esc)(?=-Taste)"), "Escape"),
    (
        re.compile(
            r"(?:\b[Dd]r\u00fccken?\s(?:[^.!?\n]{0,40}\s)?|\bTaste\s|\+\s?)(?P<short>Entf)(?!\w)"
        ),
        "Entfernen",
    ),
    (re.compile(r"(?<!\w)(?P<short>Entf)(?=-Taste)"), "Entfernen"),
    (
        re.compile(
            r"(?:\b[Dd]r\u00fccken?\s(?:[^.!?\n]{0,40}\s)?|\bTaste\s|\+\s?)(?P<short>Einfg)(?!\w)"
        ),
        "Einf\u00fcgen",
    ),
    (re.compile(r"(?<!\w)(?P<short>Einfg)(?=-Taste)"), "Einf\u00fcgen"),
    # a feast, a headword, a theorem, an account, an office and a school day (#3108)
    *(
        (
            re.compile(
                rf"(?<![\w.])(?P<short>{short}\.)(?=,\s\d{{1,2}}(?:[.:]\d\d)?\s?(?:h|Uhr)(?!\w))"
            ),
            day,
        )
        for short, day in (
            *(("Mo", "Montag"), ("Di", "Dienstag"), ("Mi", "Mittwoch"), ("Do", "Donnerstag")),
            *(("Fr", "Freitag"), ("Sa", "Samstag"), ("So", "Sonntag")),
        )
    ),
    (re.compile(r"(?<![\w.])(?P<short>s\.\s?v\.\s)(?=[\u201e\"\u00bb\u201c\u201a])"), "sub voce "),
    (
        re.compile(
            r"\b(?:Mio\.|Mrd\.|Millionen|Milliarden|Tsd\.|Tausend)\s(?P<short>Param\.(?=\s[a-z]|[,;)])|Param(?=\.))"
        ),
        "Parameter",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Alg\.)(?=\s\d)"), "Algorithmus"),
    (re.compile(r"\bAlg(?:\.|orithmus)\s\d+,\s(?P<short>Z\.)(?=\s\d)"), "Zeile"),
    (re.compile(r"(?<![\w.])(?P<short>Lem\.)(?=\s\d)"), "Lemma"),
    (
        re.compile(r"(?<![\w.])(?<!\d\s)(?<!\d\.\s)(?P<short>Kor\.)(?=\s\d+(?![\d,:]|\sKomma))"),
        "Korollar",
    ),
    (re.compile(r"(?:%|\bProzent)\s(?P<short>org\.\sC)(?!\w)"), "organischer Kohlenstoff"),
    (re.compile(r"(?<!\w)(?P<short>T\u20ac|TEUR)(?!\w)"), "Tausend Euro"),
    (re.compile(r"(?<!\w)(?P<short>BLZ)(?=:?\s\d)"), "Bankleitzahl"),
    (re.compile(r"\bKfz-(?P<short>Kennz\.\s)(?=[A-Z\u00c4\u00d6\u00dc])"), "Kennzeichen "),
    (re.compile(r"\bKfz-(?P<short>Kennz\.)(?=\s[a-z\u00e4\u00f6\u00fc]|[,;:)])"), "Kennzeichen"),
    (re.compile(r"(?<![\w.])(?P<short>Inh\.\s(?:Fr\.|Frau)\s)"), "Inhaberin Frau "),
    (re.compile(r"(?<!\w)(?P<short>WiSe)(?![\w-])"), "Wintersemester"),
    (re.compile(r"(?<!\w)(?P<short>SoSe)(?![\w-])"), "Sommersemester"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Inh\.\s)(?=(?:(?:Hr\.|Herr|Dr\.)\s|[A-Z\u00c4\u00d6\u00dc]\.\s[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc]))"
        ),
        "Inhaber ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Vors\.\s?Ri\.)(?=\sam\s)"), "Vorsitzender Richter"),
    (
        re.compile(
            r"(?<![\w.])(?<!Vors\.\s)(?P<short>Ri\.)(?=\sam\s(?:AG|LG|OLG|KG|BGH|VG|OVG|SG)(?!\w))"
        ),
        "Richter",
    ),
    (
        re.compile(
            r"\b(?:Ri\.|Richter(?:in)?)\sam\s(?:AG|LG|OLG|KG|BGH|VG|OVG|SG)\s(?P<short>a\.\s?D\.)(?=\s[a-z\u00e4\u00f6\u00fc]|[,;)])"
        ),
        "au\u00dfer Dienst",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>Mitgl\.\sd\.\s)(?=[A-Z\u00c4\u00d6\u00dc][\w-]+s(?!\w))"),
        "Mitglied des ",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Fs\.-Sem\.)(?=\s[a-z]|[,;)])"), "Fachsemester"),
    (re.compile(r"(?<![\d.,])(?!1\s)\d+\s(?P<short>SWS)(?!\w)"), "Semesterwochenstunden"),
    (re.compile(r"(?:\bStd\.|\bStunde),\s(?P<short>R\.)(?=\s\d)"), "Raum"),
    (
        re.compile(
            r"\b(?:der|zur|die|jeder|erste|letzten?)\s\d{1,2}\.\s(?P<short>Std\.)(?=,|\s[a-z])"
        ),
        "Stunde",
    ),
    # tides, an extension, an invitation and a flat (#3107)
    (re.compile(r"(?<!\w)(?P<short>HW)(?=:?\s\d\d?:\d\d(?!\d))"), "Hochwasser"),
    (re.compile(r"(?<!\w)(?P<short>NW)(?=:?\s\d\d?:\d\d(?!\d))"), "Niedrigwasser"),
    (re.compile(r"\b(?:Tel\.|Telefon)[^.\n]{4,30},\s(?P<short>App\.)(?=\s\d)"), "Apparat"),
    (re.compile(r"(?<![\w.])(?P<short>U\.\s?A\.\s?w\.\s?g\.)(?!\w)"), "Um Antwort wird gebeten"),
    (re.compile(r"(?<![\w.])(?P<short>u\.\s?A\.\s?w\.\s?g\.)(?!\w)"), "um Antwort wird gebeten"),
    (
        re.compile(
            r"\b[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df-]+\s(?P<short>jun)(?=\.\s*\Z)"
        ),
        "junior",
    ),
    (re.compile(r"(?:(?<=\d\sm\u00b2,\s)|(?<=Quadratmeter,\s))(?P<short>EG)(?!\w)"), "Erdgeschoss"),
    (
        re.compile(
            r"\b(?:EG|OG|DG|Erdgeschoss|Obergeschoss|Zi\.|Zimmer),\s(?P<short>Blk\.)(?=[,;)]|\s[a-z])"
        ),
        "Balkon",
    ),
    (re.compile(r"\b(?:bei|ab|bis|nach|von|am)\s(?P<short>km)(?=\s\d)"), "Kilometer"),
    # a station, a lecture, a match, a practice and a meal (#3104)
    (
        re.compile(
            r"\b(?:(?:Hbf|Bf|Bhf)\.?|(?:Haupt)?[Bb]ahnhof),?\s(?P<short>Gl\.)(?=\s\d{1,2}(?!\d))"
        ),
        "Gleis",
    ),
    (re.compile(r"(?<![\w.])(?P<short>s\.\s?t\.)(?=\sum\s\d)"), "sine tempore"),
    (re.compile(r"(?<![\w.])(?P<short>c\.\s?t\.)(?=\sum\s\d)"), "cum tempore"),
    (
        re.compile(
            r"\b(?:Gelb|Rot|Karte|Freisto\u00df|Ecke|Elfmeter|Tor|Einwurf)\s(?P<short>f\.)(?=\s[A-Z\u00c4\u00d6\u00dc])"
        ),
        "f\u00fcr",
    ),
    (
        re.compile(r"(?<!\w)(?P<short>Sprechz\.\s)(?=(?:Mo|Di|Mi|Do|Fr|Sa|t\u00e4gl|n\.))"),
        "Sprechzeiten ",
    ),
    (re.compile(r"(?<!\w)(?P<short>Sprechz\.)(?=:)"), "Sprechzeiten"),
    *(
        (
            re.compile(
                rf"(?<![\w.])(?P<short>{short}\.)(?=\s(?:nachm|vorm|nachmittags|vormittags)(?!\w))"
            ),
            day,
        )
        for short, day in (
            *(("Mo", "Montag"), ("Di", "Dienstag"), ("Mi", "Mittwoch"), ("Do", "Donnerstag")),
            *(("Fr", "Freitag"), ("Sa", "Samstag"), ("So", "Sonntag")),
        )
    ),
    *(
        (
            re.compile(
                r"\b(?:(?:Mo|Di|Mi|Do|Fr|Sa|So)\.?|\w+tags?|Mittwochs?)\s"
                rf"(?P<short>{short}\.)(?=\s(?:geschl|ge\u00f6ffnet|nur|n\.|von|\d))"
            ),
            words,
        )
        for short, words in (("nachm", "nachmittags"), ("vorm", "vormittags"))
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>nachm\.)(?=\s[a-z\u00e4\u00f6\u00fc\d]|[,;)])"),
        "nachmittags",
    ),
    (
        re.compile(
            r"\b(?:nachm\.|vorm\.|nachmittags|vormittags)\s(?P<short>geschl\.(?=\s[a-z]|[,;)])|geschl(?=\.))"
        ),
        "geschlossen",
    ),
    (
        re.compile(
            r"\d\s(?:MM|Monatsmieten|KM|Kaltmieten)\s(?P<short>Kt\.(?=\s[a-z]|[,;)])|Kt(?!\w))"
        ),
        "Kaution",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Pat\.\sm\.)(?=,)"), "Patient m\u00e4nnlich"),
    (re.compile(r"(?<![\w.])(?P<short>Pat\.\sw\.)(?=,)"), "Patientin weiblich"),
    (
        re.compile(
            r"\b(?:kcal|kJ|\w*kalorien|Gramm|g|\u20ac|Euro)(?P<short>/(?:Port\.(?=\s[a-z]|[,;)])|Port(?=\.)))"
        ),
        " pro Portion",
    ),
    (re.compile(r"(?<!\w)(?P<short>Div\.-R)(?=endite)"), "Dividendenr"),
    *_days_and_hours(" Tag", " Tage", " Stunde", " Stunden"),
    # a coin's sides, a verse, a chromosome, "at once" and a school's people (#3099)
    (re.compile(r"(?<![\w.])(?P<short>Vs\.)(?=:|\s\(|\s(?:und|u\.)\sRs\.)"), "Vorderseite"),
    (
        re.compile(r"(?<![\w.])V(?:s\.|orderseite)[^()\n]{1,120}?(?P<short>(?<!\w)Rs\.)(?!\w)"),
        "R\u00fcckseite",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Vs\.)(?=\s\d+(?!\d|\s?[\u2013-]\s?\d|\sbis\s))"), "Vers"),
    (re.compile(r"(?<![\w.])(?P<short>Vs\.)(?=\s\d+(?:\s?[\u2013-]\s?\d|\sbis\s\d))"), "Verse"),
    (re.compile(r"(?<![\w.])(?P<short>Chr\.)(?=\s(?:\d{1,2}|[XY])[pq]\d)"), "Chromosom"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>sof\.)(?=\s(?:f\u00e4llig|lieferbar|verf\u00fcgbar|frei|beziehbar"
            r"|zahlbar|gesucht|zu|ab)(?!\w))"
        ),
        "sofort",
    ),
    *_shortened(r"(?<=\d\s[mcdk]m\s)", "h", "hoch"),
    *_shortened(r"(?<=\d\sm\s)", "h", "hoch"),
    *(
        rule
        for short, women, men in (
            ("SuS", "Sch\u00fclerinnen", "Sch\u00fcler"),
            ("LuL", "Lehrerinnen", "Lehrer"),
            ("KuK", "Kolleginnen", "Kollegen"),
        )
        for rule in (
            (
                re.compile(rf"{_TO_PEOPLE}(?P<short>{short})(?!\w|\s?[()/-])"),
                f"{women} und {men.removesuffix('n')}n",
            ),
            (
                re.compile(
                    r"(?<!\b[Mm]it\s)(?<!\b[Vv]on\s)(?<!\b[Bb]ei\s)(?<!\b[Zz]u\s)(?<!\b[Aa]us\s)"
                    r"(?<!\w)(?:\d\d?|[Dd]ie|[Vv]iele|[Aa]lle|[Ee]inige|und|[Dd]er)\s"
                    rf"(?P<short>{short})(?!\w|\s?[()/-])"
                ),
                f"{women} und {men}",
            ),
        )
    ),
    # a floor, a book's pages, an edition, a time to pay, a recipe and a telephone (#3096)
    (re.compile(r"\b(?:[Ii]m|[Dd]as)\s(?P<short>EG)(?=\s(?:li|re|mi)\.)"), "Erdgeschoss"),
    (re.compile(r"(?<=\d\sS\.\s)(?P<short>u\.)(?=\s\d)"), "und"),
    *(
        (
            re.compile(rf"(?<![\w.])(?P<short>{short}\.{gap})(?={goes_on}{_EDITION})"),
            f"{words}{space}",
        )
        for short, words in (("verb", "verbesserte"), ("erg", "erg\u00e4nzte"))
        for gap, goes_on, space in ((r"\s", "", " "), ("", r",\s", ""))
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>innerh\.)(?=\s\d+\s(?:Tg\.|Tage[ns]?|Wo\.|Wochen|Mon\.|Monaten?))"
        ),
        "innerhalb von",
    ),
    (
        re.compile(r"(?:\binnerh\.|\binnerhalb(?:\svon)?|\bbinnen)\s\d+\s(?P<short>Tg\.)(?!\w)"),
        "Tagen",
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>Zub\.)(?=:?\s(?:ca\.\s|zirka\s)?\d+\s(?:Min|Std|h\b))"),
        "Zubereitung",
    ),
    (re.compile(r"(?<=\()(?P<short>App\.)(?=\s\d)"), "Apparat"),
    (
        re.compile(
            r"\d(?:\sMio\.|\sMrd\.|\s%|\sMillionen|\sMilliarden|\sProzent)?\s\((?P<short>gesch\.)(?=\))"
        ),
        "gesch\u00e4tzt",
    ),
    (re.compile(r"\bProf(?:\.|essor(?:in)?)\s(?P<short>em\.\s)(?=[A-Z])"), "emeritus "),
    # a table's least and most, a plot of land and a size (#3095)
    (
        re.compile(
            r"(?<![\w.])(?P<short>Min\.)(?=\s[^\s,;/]{1,8}(?:,\d{1,3})?(?:\s?[^\s\d,;]{1,4})?[,;/]\s?Max(?:\.|imum|imal)\s\d)"
        ),
        "Minimum",
    ),
    (
        re.compile(
            r"(?<![\w.])Min(?:\.|imum)\s[^\s,;/]{1,8}(?:,\d{1,3})?(?:\s?[^\s\d,;]{1,4})?[,;/]\s?(?P<short>Max\.)(?=\s\d)"
        ),
        "Maximum",
    ),
    (
        re.compile(
            r"\bJ(?:\.|ahren?)\s\d{1,2}\s(?P<short>M\.)(?=\s(?:alt|altes?|alter)(?!\w)|[,;)])"
        ),
        "Monate",
    ),
    (re.compile(r"(?<![\w.])(?P<short>Flst\.)(?=\s(?:Nr\.\s?|Nummer\s)?\d)"), "Flurst\u00fcck"),
    (re.compile(r"(?<![\w.])(?P<short>Flste\.)(?=\s(?:Nr\.\s?|Nummer\s)?\d)"), "Flurst\u00fccke"),
    (
        re.compile(
            r"(?<![\w.])(?P<short>Gr\.\s)(?=(?:X{0,3}[SL]|M|[2-6]\d(?:\s?\u00bd|/[2-6]\d)?)(?:\s?[,;)]|\s(?:und|u\.|oder|bis)\s))"
        ),
        "Gr\u00f6\u00dfe ",
    ),
    # "Pr\u00e4s. Ind. Akt.", "12,3 Gpt/l", "; a. A. M\u00fcller", "der Kl. nicht" (#3094)
    (re.compile(r"(?<![\w.])(?P<short>Ind\.\s)(?=(?:Akt|Pass)\.)"), "Indikativ "),
    (re.compile(r"(?:\bInd\.|\bKonj\.|\bIndikativ|\bKonjunktiv)\s(?P<short>Akt\.)"), "Aktiv"),
    (re.compile(r"(?:\bInd\.|\bKonj\.|\bIndikativ|\bKonjunktiv)\s(?P<short>Pass\.)"), "Passiv"),
    *(
        (
            re.compile(
                # "Im Ahd. und Mhd. lautet": the language, in its own case
                r"(?<!\bund\s)(?<!\b[Ii]m\s)(?<!\bdem\s)(?<!\bdes\s)(?<!\bvom\s)(?<!\bins\s)"
                rf"(?<![\w.])(?P<short>{short}\.\s)(?=[a-z\u00e0-\u00ff\u0101-\u017f*]+(?!\w|\.))"
            ),
            f"{words} ",
        )
        for short, words in (
            ("Ahd", "Althochdeutsch"),
            ("Mhd", "Mittelhochdeutsch"),
            ("Nhd", "Neuhochdeutsch"),
            ("Fnhd", "Fr\u00fchneuhochdeutsch"),
        )
    ),
    (re.compile(r"(?<=\d\s)(?P<short>Gpt)(?=/[lL](?!\w))"), "Gigapartikel"),
    (re.compile(r"(?<=\d\s)(?P<short>Tpt)(?=/[lL](?!\w))"), "Terapartikel"),
    (
        re.compile(
            r"(?<=[;,]\s)(?P<short>a\.\s?A\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]{2})"
        ),
        "anderer Ansicht ",
    ),
    (re.compile(r"\bBekl\.[^.;:!?]*\sder\s(?P<short>Kl\.)(?!\w)"), "Kl\u00e4ger"),
    (re.compile(rf"{_NOMINATIVE}(?P<short>Bekl\.)(?!\w)"), "Beklagte"),
    (re.compile(rf"{_NOMINATIVE}(?P<short>Kl\.)(?!\w)"), "Kl\u00e4ger"),
    (
        re.compile(rf"\b(?:[Ee]in|[Dd]er|[Dd]ieser)\s{_OF_AN_AGE}(?P<short>Pat\.){_WARD}"),
        "Patient",
    ),
    (
        re.compile(
            rf"\b(?:[Ee]iner?|[Dd]ie|[Dd]iese|(?:[Bb]ei|[Mm]it|[Vv]on|zu)\s(?:d|dies)er)\s"
            rf"{_OF_AN_AGE}(?P<short>Pat\.){_WARD}"
        ),
        "Patientin",
    ),
    (
        re.compile(
            rf"\b(?:[Ee]ine[mns]|[Dd]e[mns]|[Dd]iese[mns]|[Bb]eim|[Vv]om|[Zz]um)\s{_OF_AN_AGE}"
            rf"(?P<short>Pat\.){_WARD}"
        ),
        "Patienten",
    ),
    (re.compile(rf"{_WITH_A}(?P<short>art\.\s){_VESSELS}"), "arterieller "),
    (re.compile(rf"{_WITH_A}(?P<short>ven\.\s){_VESSELS}"), "ven\u00f6ser "),
    # "gg\u00fc. VJ um 3 %", "(Vm.: 2,1 %)"
    *(
        rule
        for letter, words in _LAST_YEARS.items()
        for rule in (
            (
                re.compile(
                    r"\b(?:[Gg]g\u00fc\.|[Gg]egen\u00fcber(?:\sdem)?|[Ii]m|[Vv]om|[Zz]um)\s"
                    rf"(?P<short>V{letter}(?:\.(?=\s[a-z\u00e4\u00f6\u00fc(\d]|[,;:)]))?)(?![\w-])"
                ),
                words,
            ),
            (
                re.compile(
                    rf"(?:(?<=\()|(?<=;\s))(?P<short>V[{letter}{letter.lower()}]\.?)(?=:?\s?[+\u2212-]?\d)"
                ),
                words,
            ),
        )
    ),
    (re.compile(r"\b[Dd]es\s(?P<short>Art\.)(?=\s?\d)"), "Artikels"),
    (
        re.compile(r"(?<=\d\s)(?P<short>ZKB)(?=\.?(?:\s*\Z|\s[a-z\u00e4\u00f6\u00fc(]|[,;)]))"),
        "Zimmer, K\u00fcche, Bad",
    ),
    (
        re.compile(r"(?<=\d\s)(?P<short>ZKBB)(?=\.?(?:\s*\Z|\s[a-z\u00e4\u00f6\u00fc(]|[,;)]))"),
        "Zimmer, K\u00fcche, Bad, Balkon",
    ),
    (re.compile(r"\d\s?%\s\([^()]{1,60}\)\s(?P<short>d\.\s?Th\.)"), "der Theorie"),
    # "1,2 Mio. Einw. (Stand: 2022)", "3.400 Ew. (Stand": no sentence ends before the bracket
    (
        re.compile(r"(?:(?<=\d\s)|(?<=Mio\.\s)|(?<=Millionen\s))(?P<short>(?:Einw|Ew)\.\s)(?=\()"),
        "Einwohner ",
    ),
    # "erw. 1480" of a place or a person is "erw\u00e4hnt", of a house "erweitert" (#3081)
    (
        re.compile(
            rf"(?:\b(?:[Ee]rstm\.|[Ee]rstmals|[Uu]rkundl\.|[Uu]rkundlich|[Zz]uerst)\s"
            rf"|\b{_A_PLACE}\s(?:wurde|wird|ist)\s"
            r"|\b(?:[Gg]eb\.|[Gg]est\.|[Gg]eboren|[Gg]estorben)\s(?:um\s)?\d{3,4},\s)"
            r"(?P<short>erw\.)(?=\s(?:um\s)?\d{3,4}(?!\d))"
        ),
        "erw\u00e4hnt",
    ),
    (
        re.compile(
            r"\b(?:[Ee]rb\.|[Ee]rbaut|[Gg]ebaut)(?:\s(?:um\s)?\d{4})?,\s(?P<short>erw\.)(?=\s(?:um\s)?\d{4}(?!\d))"
        ),
        "erweitert",
    ),
    (re.compile(r"\bTbl\.\s(?P<short>tgl\.)(?=[,;)])"), "t\u00e4glich"),
    (re.compile(r"\bTabletten?\s(?P<short>tgl\.)(?=[,;)])"), "t\u00e4glich"),
    (
        re.compile(
            r"\bA\s?\d{1,3},?\s(?P<short>Ausf\.\s)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc])"
        ),
        "Ausfahrt ",
    ),
    (re.compile(rf"{_FREE}(?P<short>Rg\.)(?=-N(?:r\.|ummer))"), "Rechnungs"),
    (re.compile(rf"{_FREE}(?P<short>Vers\.)(?=-N(?:r\.|ummer))"), "Versicherungs"),
    # "Zimmer m. Fr\u00fchst.", "45 \u20ac p. P./Nacht"
    (
        re.compile(
            rf"{_FREE}(?P<short>m\.\s)(?=(?:Fr\u00fchst|Dusche|Du\.|Bad|Balkon|WC|Meerblick)(?!\w))"
        ),
        "mit ",
    ),
    *_shortened(r"\b(?:m\.|mit|inkl\.|inklusive|ohne|o\.)\s", "Fr\u00fchst", "Fr\u00fchst\u00fcck"),
    (
        re.compile(rf"{_FREE}(?P<short>p\.\s?P\.\s?/\s?)(?=(?:Nacht|Tag|Woche|Monat)(?!\w))"),
        "pro Person und ",
    ),
    (re.compile(rf"{_FREE}(?P<short>BJ)(?=:?\s(?:19|20)\d\d(?!\d))"), "Baujahr"),
    (re.compile(rf"{_FREE}(?P<short>Lfz\.)(?=:?\s\d)"), "Laufzeit"),
    (re.compile(r"(?:\u20ac|\bEuro|\bEUR)\s(?P<short>VH?B)(?!\w)"), "Verhandlungsbasis"),
    (re.compile(r"(?<!\w)(?P<short>VH?B)(?=:?\s\d[\d.]*\s?(?:\u20ac|Euro))"), "Verhandlungsbasis"),
    (
        re.compile(
            r"(?<!\w)(?P<short>K\u00fc\.)(?=,\s(?:Bad|Diele|Du\.|WC|Balkon|Blk|Flur)|\s(?:u\."
            r"|und|neu)(?!\w))"
        ),
        "K\u00fcche",
    ),
    (re.compile(r"(?<=\d\s)(?P<short>bpm)(?!\w)"), "Schl\u00e4ge pro Minute"),
    (
        re.compile(r"(?<!\w)(?<!\dm\s)(?<!\d\sm\s)(?P<short>\u00fc\.\s)(?=(?:NN|NHN)(?!\w))"),
        "\u00fcber ",
    ),
    (re.compile(r"\b[Ii][mn]\s(?P<short>M\.)(?=\s1\s?:\s?\d)"), "Ma\u00dfstab"),
    *(
        (
            re.compile(
                rf"(?:^|[,;(]\s?)(?P<short>{short})(?=\s(?:ab|bis)\s\d\d?(?:[.:]\d\d)?\s(?:Uhr"
                rf"|h)(?!\w))"
            ),
            day,
        )
        for short, day in (
            *(("Mo", "Montag"), ("Di", "Dienstag"), ("Mi", "Mittwoch"), ("Do", "Donnerstag")),
            *(("Fr", "Freitag"), ("Sa", "Samstag")),
        )
    ),
    (
        re.compile(r",\s(?P<short>So)(?=\s(?:ab|bis)\s\d\d?(?:[.:]\d\d)?\s(?:Uhr|h)(?!\w))"),
        "Sonntag",
    ),
    # "Pat. (m, 45 J.)", "v. 1.1. b. 31.12.", "a. d. Schweiz" (#3074)
    (re.compile(r"(?<![\w.])(?P<short>Pat\.)(?=\s\(m[\u00e4,.\s])"), "Patient"),
    (re.compile(r"(?<![\w.])(?P<short>Pat\.)(?=\s\([wf][e,.\s])"), "Patientin"),
    (
        re.compile(r"\d\.\s(?P<short>b\.\s)(?=\d{1,2}\.\s?(?:\d{1,2}\.|[JFMASOND][a-z\u00e4]))"),
        "bis ",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>a\.\s?d\.\s)(?=(?:Schweiz|T\u00fcrkei|Ukraine|Slowakei"
            r"|Mongolei|Steiermark"
            r"|Lausitz|Toskana|Bretagne|Normandie|Provence|Karibik|Region|Umgebung|Stadt"
            r"|Gegend)(?!\w))"
        ),
        "aus der ",
    ),
    *(
        (re.compile(rf"\b(?:Stock|Etage|[EODU]G)\s(?P<short>{short}){_ENDS}"), words)
        for short, words in (("li", "links"), ("re", "rechts"))
    ),
    *(
        (
            re.compile(
                rf"(?<=\w\s)(?P<short>z\.\s)(?=[A-Z\u00c4\u00d6\u00dc])(?=\w*?(?i:{nouns})(?!\w))"
            ),
            words,
        )
        for words, nouns in _TO_THE.items()
    ),
    (
        re.compile(r"(?<![\w.])(?P<short>Bj\.)(?=:?\s(?:\d{1,2}/\d{2,4}|(?:19|20)\d\d)(?!\d))"),
        "Baujahr",
    ),
    # "v. 3.\u20135. Mai", "v. Mo. bis Fr."
    (
        re.compile(
            r"(?<![\w.])(?P<short>v\.\s)(?=\d{1,2}\.(?:\s?[\u2013-]\s?|\s(?:bis|und)\s)\d{1,2}\.\s?"
            r"(?:\d{1,2}\.|Jan|Feb|M\u00e4r|Apr|Mai|Jun|Jul|Aug|Sep|Okt|Nov|Dez))"
        ),
        "vom ",
    ),
    (
        re.compile(
            rf"(?<![\w.])(?P<short>v\.\s)(?={_DAY_SHORT}\s?(?:[\u2013-]|bis)\s?{_DAY_SHORT})"
        ),
        "von ",
    ),
    (re.compile(r"\d\s(?:h|Uhr)\s(?P<short>s\.\s?t\.)(?!\w)"), "sine tempore"),
    (
        re.compile(rf"{_TRAIN}[^.;:!?]{{0,50}}\b(?:auf|von|an|am|zu)\s(?P<short>Gl\.)(?=\s\d)"),
        "Gleis",
    ),
    (
        re.compile(
            r"\bauf\s(?P<short>Gl\.)"
            r"(?=\s\d{1,2}(?:\s(?:ein|ab|steht|bereit|f\u00e4hrt|h\u00e4lt)(?!\w)|[,;)]|\.?\s*\Z))"
        ),
        "Gleis",
    ),
    (
        re.compile(
            r"(?<![\w.])(?P<short>V\.\s?a\.\s)"
            r"(?=(?:LE|TVT|KHK|MI|ACS|TIA|TBC|Tbc|COPD|MS|HWI|TVT|pAVK|NSTEMI|STEMI|SAB|SHT)(?!\w))"
        ),
        "Verdacht auf ",
    ),
    # "ein 1,78 m gr. Mann": the ending follows the article
    *(
        (
            re.compile(
                rf"\b(?i:{article})\s\d(?:,\d+)?\s(?:m|cm)\s(?P<short>gr\.\s)"
                rf"(?=(?:{nouns})(?!\w))"
            ),
            f"{words} ",
        )
        for article, nouns, words in (
            ("ein", "Mann|Baum|Junge|Kerl|Zaun|Hund|Fisch|Turm|Stein", "gro\u00dfer"),
            ("ein", "Kind|M\u00e4dchen|Tier|Bild|Kreuz|Loch|Modell", "gro\u00dfes"),
            ("eine|die|der|das", r"[A-Z\u00c4\u00d6\u00dc]\w+", "gro\u00dfe"),
            ("einen|einem|einer|den|dem|des", r"[A-Z\u00c4\u00d6\u00dc]\w+", "gro\u00dfen"),
        )
    ),
)

_WINDS = {"N": "North", "S": "South", "E": "East", "W": "West"}
_STREET = re.compile(
    r"(?<![\w.$\u20ac\u00a3-])\d{1,5}\s(?P<way>(?P<wind>[NSEW])\.)"
    r"(?=\s(?:[A-Z][a-z]+|\d{1,3}(?:st|nd|rd|th|d))"
    r"(?:\s[A-Z][a-z]+)?\s(?:St|Ave|Rd|Blvd|Dr|Ln|Pl|Ct|Pkwy|Hwy|Street|Avenue|Road|Boulevard|Drive"
    r"|Lane|Place|Court|Way)(?![a-z]))"
)
_SUM = re.compile(r"(?:US|C|A|HK)?[$\u20ac\u00a3]\s?\d[\d,]*(?:\.\d+)?(?P<short>\s?mm)(?!\w)")
_FOOT_AND_INCH = re.compile(r"(?<![\w.,-])\d(?P<foot>-ft\.)\s\d{1,2}(?P<inch>-in\.)(?=\s[a-z])")
# "TID x 10 d", also as the dose is read: "three times a day x 10 days" (#3104)
_DOSED_FOR_DAYS = re.compile(
    r"\b(?:[BTQ]ID|[btq]id|QD|QHS|qhs|q\d{1,2}h|PRN|daily|(?:once|twice|times)\sa\sday)\s"
    r"(?P<short>[\u00d7x])(?=\s?\d+\s?(?:days?|d|weeks?|wks?|months?)(?!\w))"
)
_FOR_DAYS = re.compile(
    rf"{_PATIENT}?\b(?:c/o|complain\w*\sof|SOB|pain|cough|fever|nausea|vomiting"
    rf"|headaches?|symptoms|dyspnea)"
    r"(?!\w)[^.;\n]{0,40}\s(?P<short>[\u00d7x])"
    r"(?=\s?\d+\s?(?:days?|d|weeks?|wks?|months?|hours?|hrs?|h)(?!\w))"
)
# "965 mb" is millibars of a low or a weather map, a file's size anywhere else (#3079)
_MILLIBARS = re.compile(
    r"(?:\b(?:[Pp]ressures?|[Ll]ow|[Hh]igh|[Hh]urricane|[Ss]torm|[Cc]yclone|[Tt]rough|[Rr]idge)\b"
    r"(?![^.,;\n]{0,40}\b(?:log|file|data|disk|memory|image|backup|download)\b)"
    r"[^.,;\n]{0,40}\s)?(?<![\w.,-])(?P<n>[1-9]\d\d|10\d\d)(?P<short>[\s-]mb)(?!\w)"
    r"(?P<map>\s(?:chart|map|level|surface|heights?|winds?|flow|ridge|trough|low|high)(?!\w))?"
)
_YEARS_OF = re.compile(
    r"(?<![\w.,-])\d{1,3}(?P<short>-J\.-)(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc])"
)
_DRIVEN = re.compile(r"(?<![\w,.])\d{1,3}(?P<short>\s?[tT]km)(?!\w)")
_A_CAR = re.compile(
    r"\b(?:Bj\.|Baujahr|EZ|Erstzulassung|T\u00dcV|Laufleistung|Kilometerstand|km-Stand"
    r"|Tachostand|gelaufen|Autos?|Wagen|Gebrauchtwagen|Pkws?|PKWs?)(?!\w)"
)
_AT_NINE = re.compile(
    r"\b[Uu]m\s(?:[01]?\d|2[0-4])(?P<short>\s?h)"
    r"(?=\s(?:c\.\s?t\.|s\.\s?t\.|im\s(?:HS|H\u00f6rsaal|Saal|Raum))|\sin\s(?:Raum|Saal))"
)
# "So., 10 h" (#3108)
_ON_SUNDAY_AT = re.compile(
    r"\b(?:(?:Mo|Di|Mi|Do|Fr|Sa|So)\.|(?:Mon|Diens|Donners|Frei|Sams|Sonn)tag|Mittwoch|Sonnabend),\s"
    r"(?:[01]?\d|2[0-4])(?P<short>\s?h)(?!\w)(?!\s(?:lang|Dauer|Fahrt|Arbeit))"
)
# "300 x g": the pull of the Earth, no unknown (#3111)
_GRAVITY = re.compile(
    r"(?<![\w.,/])\d{1,3}(?:[.,]?\d{3})?(?P<short>\s?[xX\u00d7]\s?)(?=g(?=[,;.)]|\s(?:for|at|and|to|in|f\u00fcr|bei|und|zentrif|abzentrif|\(|4)|\Z))"
)
_FREESTYLE = re.compile(
    r"(?<![\w.,x\u00d7])(?:50|[1248]00|1500)(?P<short>\s?m)(?=\s(?:free|freestyle|back|backstroke|breast"
    r"|breaststroke|fly|butterfly|IM|medley|hurdles|sprint|dash|final|race)(?!\w))"
)
_FISCAL = re.compile(r"(?<!\w)(?P<short>FY['\u2019]?)(?=[12]\d(?![\w/]))")
_HALF_YEAR = re.compile(
    r"(?<!\w)(?P<short>(?:(?P<n>[12])H['\u2019]?|H(?P<m>[12])['\u2019])(?P<year>1[5-9]|[23]\d))(?![\w/]|\s(?:NMR|spectr|HSQC|signal|COSY))"
)
_RELAY = re.compile(
    r"(?<![\w.,])4\s?[xX\u00d7]\s?[1-8]00(?P<short>\s?m)"
    r"(?=\s(?:(?:mixed|medley|free|freestyle|women's|men's)\s){0,2}(?:relays?|teams?)(?!\w))"
)
_HALF_A_CUP = re.compile(rf"(?<!\d\s)\d/\d\s(?P<short>c){IN_A_BOWL}")
_MAINS = re.compile(r"(?<![\w.,])\d+(?P<short>\s?V\s?~)(?![\w~])")
# "Kl. 10b, 5. Std., R. 204"
_NTH_LESSON = re.compile(r"(?<=,\s)(?P<short>(?P<n>[1-9]|1[0-2])\.\sStd\.)(?=[,;)])")
_NTH = (
    *("erste", "zweite", "dritte", "vierte", "f\u00fcnfte", "sechste", "siebte", "achte"),
    *("neunte", "zehnte", "elfte", "zw\u00f6lfte"),
)
_SENTENCE_ENDS = re.compile(r"\s*\Z|\s+[A-Z\u00c4\u00d6\u00dc]")
# "1,5T Parameter" (#3103)
_TRILLIONS = re.compile(
    r"(?<![\w.,/])(?P<short>(?P<n>\d{1,3}(?:,\d+)?)T)"
    r"(?=[ -](?:Parametern?|Tokens?|Gewichten?)(?!\w))"
)
_IN_THE_MINUTE = re.compile(
    r"\b(?:in|ab|bis)\s(?:zu\s)?der\s(?:\d+\.,?\s(?:und\s"
    r"|,\s)?)*\d+\.(?:\+\d+)?\s(?P<short>Min\.)(?!\w)"
)


# "Lfz. 10 J.", "eine Laufzeit von 10 J.": years of a loan, no joules (#3081)
_TERM = re.compile(
    r"\b(?:Lfz\.|(?:Rest|Mindest|Vertrags)?[Ll]aufzeit|Zinsbindung|Garantie|Haltbarkeit|Lebensdauer):?\s"
    r"(?:(?:betr\u00e4gt|betrug|ist|war|\u00fcber|(?P<of>von))\s)?(?:(?:ca|max|mind)\.\s)?"
    r"\d{1,3}(?P<short>\sJ\.)(?!\w)"
)
# "Kinder u. 6 J. frei", "Personen \u00fc. 65 J."
_UNDER_AGE = re.compile(
    r"\b(?:Kinder|Jugendliche|Personen|Pers\.|Sch\u00fcler|Besucher|G\u00e4ste|Jungen|M\u00e4dchen|M\u00e4nner"
    r"|Frauen|Patienten|Erwachsene|Senioren)\s(?:(?P<under>u\.)|(?P<over>\u00fc\.))\s\d{1,2}(?P<short>\sJ\.)(?!\w)"
)
_LESSONS = re.compile(
    r"(?<![\d.,\u00bd]\s)(?<!\w)(?P<short>Std\.\s(?P<n>[1-9])/(?P<d>[2-9]|1[0-2]))(?![\w/.,]\d|\w)"
)
_STREAMED = re.compile(
    r"(?<![\w.,])(?P<short>(?P<what>[248]K|\d{3,4}p)\s?@\s?)(?=\d{2,3}\s?(?:Hz|fps)(?!\w))"
)
# "the odds were 5/1", "at odds of 7/2" (#3096)
_ODDS = re.compile(
    r"\b[Oo]dds\s(?:of|were|are|at|was|stood at|fell to|rose to)\s"
    r"(?:[1-9]\d{0,2})(?P<short>/)[1-9]\d?(?![\w/]|[.,]\d)"
)
# "Apgar scores were 8/9 at 1/5 min": the scores and their minutes (#3099)
_APGAR = re.compile(
    r"\b(?:Apgar|APGAR)(?!\w)[^.;\n]{0,40}?(?<![\w/.])(?!\d{1,2}/10(?!\sat|\safter))(?:\d{1,2})(?P<a>/)\d{1,2}(?:(?P<b>/)\d{1,2})?"
    r"(?:\s(?:at|after)\s1(?P<c>/)5(?:(?P<d>/)10)?(?:(?P<min>\s?mins?)(?!\w)|(?=\smin)))?"
    r"(?![\w/]|[.,]\d)"
)
_HALF_BEFORE = re.compile(
    r"(?:\bJh\.|\bJahrhunderts?|\bJhs?\.)[,\s]{0,2}\(?(?P<short>(?P<n>[12])\.\sH\.)(?=\s*[,;)]|\s*\Z)"
)
_HALF_OF = re.compile(
    r"(?<![\w.])(?P<the>[Dd]er\s|[Dd]ie\s)?(?P<short>(?P<n>[12])\.\sH\.)"
    r"(?=\sdes\s\d{1,2}\.\s?(?:Jh|Jahrh))"
)
_TIMBER = re.compile(
    r"(?<![\w.,/])(?:1|2|4|6|8)(?P<short>\s?[x\u00d7]\s?)(?=(?:2|3|4|6|8|10|12)\s(?:[a-z]+\s)?"
    r"(?:studs?|posts?|boards?|beams?|joists?|rafters?|planks?|lumber|timbers?|headers?)(?!\w))"
)
_ON_CENTRE = re.compile(
    r"(?<![\w.,])\d{1,2}(?P<short>\s?(?:[\"\u2033\u201d]|in\.|inches)\s?o\.\s?c\.)(?!\w)"
)


# "a lone "t" stays" (#2748) but where the text names a weight, a load or a harvest (#3095)
_TONNES = re.compile(
    r"(?P<of>\b[Aa]n?\s)?(?<![\w.,/^+*\u00b7\u00d7\u2212-])(?P<number>\d[\d.,]{0,12}|\d{1,4}\sKomma(?:\s\d){1,3})"
    r"[ \u00a0](?P<short>k?t(?:\.(?=\s[a-z]))?)(?![\w/^_\u00b2\u00b3\u207b(\[\u00b7\u00d7'\u2032-]"
    r"|\.\w|\s?[=<>\u2264\u2265+*\u00b7\u00d7\u2212/^]|\s-)"
)
_WEIGHED = {
    "en": re.compile(
        r"(?i:\b(?:weigh(?:s|ed|ing|t)?|displac(?:es|ed|ement)|tonnage|cargo(?:es)?|payloads?|tonnes?|lorr(?:y|ies)"
        r"|trucks?|freight(?:ers?)?|ships?|vessels?|tankers?|harvest(?:s|ed)?|crops?|coal|steel|wheat|grain|cement|gravel|landfill)\b)"
        r"|\d\sk?t\sof\s|\d\st\s(?:CO|carbon|loads?\b|cranes?\b|press(?:es)?\b)"
    ),
    "de": re.compile(
        r"\b(?:wiegt|wiegen|wog|wogen|gewogen|Tonnen?|Tonnage|Lkws?|LKWs?|zGG|zGM|Nutzlast|Tragf\u00e4higkeit|Traglast"
        r"|verdr\u00e4ngte?n?|Verdr\u00e4ngung|[Gg]eerntet|Kohle|Stahl|Weizen|Getreide|Zement|Kies|[Kk]ran|Schiff|Tanker|laden|beladen|M\u00fcll|Abfall|Schrott"
        r"|\w*(?:[Gg]ewicht|[Mm]asse|[Ll]adung|[Ee]rnte|[Ff]racht|[Ff]rachter))\b"
        r"|\d\sk?t\s(?:CO|[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]{3})"
    ),
}
_A_LOAD = re.compile(
    r"\s(?:(?:heavy|steel|mobile)\s)?(?:trucks?|lorr(?:y|ies)|loads?|cranes?|vans?|ships?|vehicles?|press(?:es)?"
    r"|excavators?|containers?|limits?|payloads?)(?!\w)"
)


def tonnes(text: str, language: str) -> Iterator[tuple[int, int, str]]:
    """Each "t" and "kt" after a number in a text that names a weight, a load or a harvest."""
    if not re.search(r"\d[ \u00a0]k?t(?!\w)", text) or not _WEIGHED[language].search(text):
        return
    for match in _TONNES.finditer(text):
        kilo = match["short"].startswith("k")
        if kilo and language == "en" and not text.startswith(" of ", match.end()):
            continue  # knots
        one = match["number"] == "1" or (
            language == "en" and (match["of"] or _A_LOAD.match(text, match.end())) and not kilo
        )
        words = (
            ("tonne" if one else "tonnes") if language == "en" else ("Tonne" if one else "Tonnen")
        )
        yield (
            *match.span("short"),
            ("kilo" + words if language == "en" else "Kilot" + words[1:]) if kilo else words,
        )


def amounts_of_a_day(text: str, language: str) -> Iterator[Candidate]:
    """Forms beside a number that the units would take for theirs."""
    for match in _GRAVITY.finditer(text):
        yield _said(match, "short", " mal " if language == "de" else " times ")
    if language == "en":
        for match in _FREESTYLE.finditer(text):
            yield _said(match, "short", " metres")
        for match in _RELAY.finditer(text):
            yield _said(match, "short", " metre")
        for match in _FISCAL.finditer(text):
            yield _said(match, "short", "fiscal year 20")
        for match in _HALF_YEAR.finditer(text):
            half = "first" if "1" in (match["n"], match["m"]) else "second"
            yield _said(match, "short", f"the {half} half of 20{match['year']}")
        for match in _HALF_A_CUP.finditer(text):
            yield _said(match, "short", "cup")
    for match in _MAINS.finditer(text):
        yield _said(match, "short", " Volt Wechselspannung" if language == "de" else " volts AC")
    if language == "de":
        for pattern in (_AT_NINE, _ON_SUNDAY_AT):
            for match in pattern.finditer(text):
                yield _said(match, "short", " Uhr")
        for match in _NTH_LESSON.finditer(text):
            yield _said(match, "short", f"{_NTH[int(match['n']) - 1]} Stunde")
        for match in _TRILLIONS.finditer(text):
            whole, comma, broken = match["n"].partition(",")
            number = whole + (f" Komma {' '.join(broken)}" if comma else "")
            one = match["n"] == "1"
            yield _said(match, "short", "eine Billion" if one else f"{number} Billionen")
        for match in _IN_THE_MINUTE.finditer(text):
            ends = _SENTENCE_ENDS.match(text, match.end()) is not None
            yield _said(match, "short", "Minute." if ends else "Minute")
        for pattern in (_HALF_BEFORE, _HALF_OF):
            for match in pattern.finditer(text):
                first = "erste" if match["n"] == "1" else "zweite"
                der = (match.groupdict().get("the") or "").lower() == "der "
                yield _said(match, "short", f"{first}{'n' if der else ''} H\u00e4lfte")
        for start, end, words in one_stitch(text):
            yield Candidate(start, end, words, f'"{text[start:end]}" read as "{words}"')
        for match in _YEARS_OF.finditer(text):
            yield _said(match, "short", "-Jahres-")
        for match in _DRIVEN.finditer(text) if _A_CAR.search(text) else ():
            yield _said(match, "short", " tausend Kilometer")
        for match in _TERM.finditer(text):
            yield _said(
                match, "short", _stopped(text, match, " Jahren" if match["of"] else " Jahre")
            )
        for match in _UNDER_AGE.finditer(text):
            under = match["under"] is not None
            yield _said(match, *(("under", "unter") if under else ("over", "\u00fcber")))
            yield _said(match, "short", _stopped(text, match, " Jahren" if under else " Jahre"))
        for match in _LESSONS.finditer(text):
            if int(match["d"]) == int(match["n"]) + 1:
                yield _said(match, "short", f"Stunde {match['n']} und {match['d']}")
        return
    for match in _STREAMED.finditer(text):
        yield _said(match, "short", f"{match['what']} at ")
    for match in _APGAR.finditer(text):
        ends = [slash for slash in "abcd" if match[slash]]
        for slash, after in zip(ends, [*ends[1:], ""], strict=True):
            listed = slash + after in ("ab", "cd")
            yield _said(match, slash, ", " if listed else " and ")
        if match["min"]:
            yield _said(match, "min", " minutes")
    for match in _TIMBER.finditer(text):
        yield _said(match, "short", " by ")
    for match in _ODDS.finditer(text):
        yield _said(match, "short", " to ")
    for match in _ON_CENTRE.finditer(text):
        yield _said(match, "short", _stopped(text, match, " inches on centre"))
    for match in _MILLIBARS.finditer(text):
        if match["map"] or match.start() < match.start("n"):
            # "a 700 mb trough" is a "700 millibar trough"; "1,032" as other units write it
            hyphen, n = match["short"][0] == "-", int(match["n"])
            words = f"{n:,}{'-' if hyphen else ' '}millibar{'' if hyphen or match['map'] else 's'}"
            printed = text[match.start("n") : match.end("short")]
            reason = f'"{printed}" read as "{words}"'
            yield Candidate(match.start("n"), match.end("short"), words, reason)
    for match in _SUM.finditer(text):
        yield _said(match, "short", " million")
    for match in _STREET.finditer(text):
        yield _said(match, "way", _WINDS[match["wind"]])
    for match in _FOOT_AND_INCH.finditer(text):
        yield _said(match, "foot", "-foot")
        yield _said(match, "inch", "-inch")
    for pattern in (_FOR_DAYS, _DOSED_FOR_DAYS):
        for match in pattern.finditer(text):
            yield _said(match, "short", "for")


def _stopped(text: str, match: re.Match[str], words: str) -> str:
    """The words with the full stop of a sentence that ends after them."""
    return words + "." * (_SENTENCE_ENDS.match(text, match.end()) is not None)


def _said(match: re.Match[str], group: str, words: str) -> Candidate:
    return Candidate(
        *match.span(group), words, f'"{match[group].strip()}" read as "{words.strip()}"'
    )
