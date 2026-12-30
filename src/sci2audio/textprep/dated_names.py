"""Names that are no author, so a year in brackets after them is a date of the text (#2794).

"Smith (2019) shows" cites Smith, and the citations step takes the year away. The same form
dates a work ("the novel Emma (1815)"), an event ("the battle of Waterloo (1815)") or a stay
("in Paris (1924), London (1948)"), and there the year is content. A name counts as no author
only where the text says so: a word for a work, an event or a person's office before it, "in"
before a country, a large city or a month, a possessive ("Shakespeare's Hamlet (1603)"), a
building's name, or an event of a short list. Where both readings are possible ("in Berlin
(1969)"), the year stays: a year too many is heard as what it is, a lost one is not missed.
"""

from __future__ import annotations

import re

_SPACE = r"[ \t\n\u00a0]+"
_YEAR = r"\((?:1\d|20)\d\d\)"

# words for a work, whose title follows, maybe of up to three words
_WORKS = {
    "en": "films?|movies?|novels?|operas?|poems?|symphony|ballets?|musicals?|albums?|paintings?"
    "|sculptures?|tragedy|sitcom"
    "|presidents?|kings?|queens?|popes?|emperors?|hurricanes?|storms?|comets?|laureates?|company",
    "de": "Films?|Romans?|Oper|Dramas?|Gedichts?|Sinfonie|Symphonie|Balletts?|Musicals?|Albums?"
    "|Gemäldes?|Skulptur|Tragödie|Novelle"
    "|Präsident(?:en)?|Kaisers?|Königs?|Königin|Papste?s?|Päpste|Stürmen?|Hurrikans?|Komet(?:en)?",
}
# words for an event with the short words that lead to its place
_EVENTS = {
    "en": r"(?:battles?|sieges?|treaty|treaties|peace|congress|earthquakes?|massacre|coronation"
    r"|eruption)\s+(?:of|at|in|near)",
    "de": r"(?:Schlacht|Belagerung|Vertrag|Vertrags|Vertrages|Frieden|Friedens|Kongress|Erdbeben"
    r"|Beben|Massaker|Ausbruch)\s+(?:von|bei|um|in|an\s+der|am|des|zu)",
}
_JOIN = {"en": r",\s+(?:and\s+|or\s+)?|\s+(?:and|or)\s+", "de": r",\s+|\s+(?:und|oder|sowie)\s+"}
_PLACES = {
    "en": "Afghanistan Algeria Argentina Australia Austria Belgium Bolivia Brazil Bulgaria Canada "
    "Chile China Colombia Croatia Cuba Denmark Egypt England Estonia Ethiopia Finland France "
    "Germany Greece Haiti Hungary Iceland India Indonesia Iran Iraq Ireland Italy Japan Kenya "
    "Latvia Lithuania Mexico Morocco Nepal Netherlands Nigeria Norway Pakistan Peru Poland "
    "Portugal Romania Russia Rwanda Scotland Serbia Singapore Slovakia Slovenia Somalia Spain "
    "Sudan Sweden Switzerland Syria Taiwan Thailand Tunisia Turkey Uganda Ukraine Uruguay "
    "Venezuela Vietnam Wales Amsterdam Antwerp Athens Atlanta Baghdad Bangkok Barcelona Beijing "
    "Berlin Bonn Boston Brussels Budapest Cairo Calgary Chernobyl Chicago Copenhagen Dresden "
    "Dublin Edinburgh Frankfurt Fukushima Geneva Glasgow Hamburg Helsinki Hiroshima Istanbul "
    "Kyoto Leipzig Lisbon Liverpool London Madrid Manchester Melbourne Milan Montreal Moscow "
    "Munich Nagano Nagasaki Oslo Paris Philadelphia Prague Rome Rotterdam Sarajevo Seoul Shanghai "
    "Stockholm Sydney Tokyo Toronto Turin Vancouver Venice Vienna Warsaw Zurich",
    "de": "Afghanistan Algerien Argentinien Australien Österreich Belgien Bolivien Brasilien "
    "Bulgarien Kanada Chile China Kolumbien Kroatien Kuba Dänemark Ägypten England Estland "
    "Äthiopien Finnland Frankreich Deutschland Griechenland Haiti Ungarn Island Indien "
    "Indonesien Iran Irak Irland Italien Japan Kenia Lettland Litauen Mexiko Marokko Nepal "
    "Nigeria Norwegen Pakistan Peru Polen Portugal Rumänien Russland Ruanda Schottland Serbien "
    "Singapur Slowenien Somalia Spanien Sudan Schweden Syrien Taiwan Thailand Tunesien Uganda "
    "Uruguay Venezuela Vietnam Wales Amsterdam Antwerpen Athen Atlanta Bagdad Bangkok Barcelona "
    "Peking Berlin Bonn Boston Brüssel Budapest Kairo Calgary Tschernobyl Chicago Kopenhagen "
    "Dresden Dublin Edinburgh Frankfurt Fukushima Genf Glasgow Hamburg Helsinki Hiroshima "
    "Istanbul Kyoto Leipzig Lissabon Liverpool London Madrid Manchester Melbourne Mailand "
    "Montreal Moskau München Nagano Nagasaki Oslo Paris Philadelphia Prag Rom Rotterdam Sarajevo "
    "Seoul Shanghai Stockholm Sydney Tokio Toronto Turin Vancouver Venedig Wien Warschau Zürich",
}
_LONG_PLACES = {
    "en": "New York|New Zealand|Los Angeles|San Francisco|Mexico City|Hong Kong|South Africa"
    "|South Korea|North Korea|Saudi Arabia|Sri Lanka|St. Louis",
    "de": "New York|Los Angeles|San Francisco|Hongkong|Neuseeland|Südafrika|Südkorea|Nordkorea"
    "|Saudi-Arabien|Sri Lanka|St. Louis|Sankt Moritz",
}


# events known by one name, and months, whose year is no source either (#2799)
_KNOWN = {
    "en": "Brexit|Woodstock|Watergate|Chernobyl|Fukushima|Hiroshima|Nagasaki|Stalingrad|Verdun",
    "de": "Brexit|Woodstock|Watergate|Tschernobyl|Fukushima|Hiroshima|Nagasaki|Stalingrad|Verdun",
}
_MONTHS = {
    "en": "January February March April May June July August September October November December",
    "de": "Januar Februar März April Mai Juni Juli August September Oktober November Dezember",
}
_BUILDINGS = "Tower|Bridge|Cathedral|Museum|Palace|Castle|Stadium|Dam|Canal|Monument|Basilica"


# the last word of a law, a treaty or an event: "(Clean Air Act, 1970)" (#2803)
_ACTS = (
    "Act|Treaty|Convention|Agreement|War|Olympics|Protocol|Accords?|Directive|Charter|Constitution"
    "|Declaration|Census|Revolution|Summit|Pact|Crisis|Games"
)


# what is counted is no author: "5000 Einwohner (2022)", "300 Germans (2020)" (#3093); a number
# that labels ("Table 2 Smith (2020)"), a year or a list's own number counts nothing
_COUNTED = {
    "en": r"(?:[Hh]undred|[Tt]housand|[Mm]illion|[Bb]illion|[Tt]rillion)",
    "de": r"(?:[Hh]undert|[Tt]ausend|Million(?:en)?|Mio\.|Milliarden?|Mrd\.|Billion(?:en)?|[Zz]wei"
    r"|[Dd]rei|[Vv]ier|[Ff]\u00fcnf|[Ss]echs|[Ss]ieben|[Aa]cht|[Nn]eun|[Zz]ehn|[Ee]lf|[Zz]w\u00f6lf"
    r"|[Vv]iele[nr]?|[Ee]inigen?|[Mm]ehreren?|[Aa]llen?|[Bb]eiden?|[Ww]enigen?|[Mm]anchen?|[Kk]einen?)",
}
_LABELS = (
    r"(?i:tab(?:le|elle)?|fig(?:ure)?|abb(?:ildung)?|chapter|ch|kap(?:itel)?|sect?(?:ion)?"
    r"|abschn(?:itt)?|pages?|pp?|seiten?|s|vol(?:ume)?|band|bd|n[ro]|nummer|number|eq(?:uation)?"
    r"|gl(?:eichung)?|ref(?:erence)?|note|anm(?:erkung)?|study|studie|experiment|part|teil|step"
    r"|schritt|box|appendix|anhang|version|phase|stage|group|gruppe|model|modell)"
)
_COUNT = re.compile(
    rf"(?P<label>(?<!\w){_LABELS}\.?\s)?(?<![\w.,:/(\[-])"
    r"(?P<n>\d{1,3}(?:[.,\u202f\u00a0 ]\d{3})+|\d+(?:[.,]\d+)?)\Z"
)
_YEAR_LIKE = re.compile(r"(?:1[89]|20)\d\d")
_YEAR_WORD = re.compile(r"\b(?:year|Jahr(?:e[ns]?)?)\Z")
_SAID_YEAR = re.compile(r"(?<![\w.,])1[1-9] hundert(?: \d\d?)?\Z")  # "Im Jahr 16 hundert 87"
_IN_A_YEAR = re.compile(
    r"\b(?:in|since|by|from|until|till|to|after|before|during|of|and|jahr(?:e[ns]?)?|seit|ab|bis|von"
    r"|nach|vor|und|um)\Z",
    re.IGNORECASE,
)


def _is_counted(said: str, language: str) -> bool:
    """True if the last word of `said` stands right after a number that counts it."""
    word = re.search(r"\s(?P<word>[^\W\d_][\w-]*)\Z", said)
    if word is None:
        return False
    before = said[: word.start()].rstrip()
    if language == "de" and _SAID_YEAR.search(before):
        return False
    if re.search(rf"(?<![\w-]){_COUNTED[language]}\Z", before):
        return True
    number = _COUNT.search(before)
    if number is None or number["label"]:
        return False
    lead = before[: number.start("n")].rstrip()
    # "1.900" and "1900" alike, as a second run sees the number (D-577)
    digits = re.sub(r"\D", "", number["n"])
    year = _YEAR_LIKE.fullmatch(digits)
    if not lead or lead[-1] in ".:;!?":
        # not a list's own number, "3 Smith (2020) shows", nor "2019 Smith (2020)"
        return len(digits) > 2 and year is None
    if _YEAR_WORD.search(lead):
        return False
    return year is None or _IN_A_YEAR.search(lead) is None


def _place(language: str) -> str:
    names = [*_PLACES[language].split(), *_LONG_PLACES[language].split("|")]
    return "(?:" + "|".join(re.escape(name).replace(r"\ ", _SPACE) for name in names) + ")"


def _months(language: str) -> str:
    return "|".join(_MONTHS[language].split())


def _alone(language: str) -> re.Pattern[str]:
    """What stands before the year in a bracket that names no author."""
    named = rf"(?:{_place(language)}|{_KNOWN[language]})"
    return re.compile(
        rf"\s*(?:{named}(?:,?\s+(?:{named}|{_months(language)}))*"
        rf"|(?:[A-Z][\w-]*\s+){{1,4}}(?:{_ACTS})),?\s*"
    )


def _compiled(language: str) -> tuple[re.Pattern[str], ...]:
    place = rf"(?:{_place(language)}|{_months(language)})"
    word = r"[A-ZÄÖÜ][\w\u2019'-]*"
    title = rf"(?:{word}{_SPACE}){{0,2}}{word}"
    leads = rf"(?i:{_WORKS[language]}|{_EVENTS[language]})"
    more = rf"{_SPACE}{_YEAR}(?:{_JOIN[language]})"
    patterns = [
        rf"(?<!\w){leads}{_SPACE}(?:{title}{more}){{0,8}}{title}\Z",
        rf"(?<!\w)[Ii]n{_SPACE}(?:{place}{more}){{0,8}}{place}\Z",
        rf"(?<!\w)(?:{_KNOWN[language]})\Z",
    ]
    if language == "en":
        patterns += [
            rf"(?<!\w){word}{_SPACE}(?:{_BUILDINGS})\Z",
            rf"(?<!\w)[A-Z]\w+['\u2019]s{_SPACE}{title}\Z",
            rf"(?<!\w)[Tt]he{_SPACE}(?:{word}{_SPACE}){{1,5}}(?:{_ACTS})\Z",
        ]
    return tuple(re.compile(pattern) for pattern in patterns)


_PATTERNS = {language: _compiled(language) for language in ("en", "de")}


def names_no_author(before: str, language: str) -> bool:
    """True if `before`, the text up to a bracket of years, ends with the name of a work, an
    event or a place, as the words before the name say."""
    said = before[-300:].rstrip()
    if _is_counted(said, language):
        return True
    return any(pattern.search(said) for pattern in _PATTERNS[language])


_ALONE = {language: _alone(language) for language in ("en", "de")}


def names_a_place_or_event(names: str, language: str) -> bool:
    """True if `names`, what a bracket holds before its year, are only places, months and
    events: "(Paris, 2015)", "(Berlin, May 2019)" (#2803)."""
    return _ALONE[language].fullmatch(names) is not None
