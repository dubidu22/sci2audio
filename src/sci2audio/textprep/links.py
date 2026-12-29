# ruff: noqa: RUF001  (dashes, quotes and symbols are meant as papers print them)
"""URLs, DOIs, arXiv identifiers and e-mail addresses are not read (TP-07, D-167 to D-170).

A voice spells a link character by character ("h t t p s colon slash slash ..."), which
buries the sentence. This step proposes one `remove` edit per run of neighbouring links
("https://a.org and www.b.org" is one run) and repairs the sentence around it, so no
"available at ." or "Contact:." is left (D-168). The first rule that applies decides what
goes with the run:

1. a bracket that holds only the run (and words like "see" or "available at") goes whole;
2. a label before it ("Contact:", "E-mail:", "Code:", ...) goes with it, and the whole
   sentence goes when the label starts it and the run ends it;
3. another colon right before it goes with it ("University of Oxford: https://...");
4. a preposition or verb right before it goes with it ("released at https://...");
5. otherwise only the run goes.

The white space before the removed text goes too (after it, at the start of a block), but
not the line break right after a soft hyphen, which the Unicode step drops with the hyphen
on both runs (#2050). A block that holds nothing but links, or a footnote that holds nothing
but its mark and links, loses its whole text in one edit, so no lone "Footnote 5." is read
(#64's intro is set aside).
Marks that hold only the run go with it; where they also hold the sentence's punctuation
('"https://a.org/code." Then'), the closing mark goes in a second edit, so the punctuation
stays as after a bare link (#1245).

A URL broken at a line end continues on the next line when it ends in a character that
cannot end a URL, or in "." before a word that looks like the rest of an address (D-170);
after a character that cannot end a URL, a next-line word that is a common English word
with no character of an address ("and", "the") goes on the sentence instead (D-449, #109).
Every reason names the link as printed, without the line breaks inside it (D-175).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace
from functools import cache
from typing import NamedTuple

from sci2audio.core import BlockKind, Document, Edit, EditKind, Span
from sci2audio.textprep.characters import INVISIBLE, clear_of_soft_line_end
from sci2audio.textprep.readings import BEFORE_LINKS, ending_at, readings_of, second_run
from sci2audio.textprep.steps import Category, Stage, StepContext, TextStep
from sci2audio.textprep.utterances import ABBREVIATIONS
from sci2audio.textprep.wordlists import abbreviations
from sci2audio.textprep.wordlists import units as unit_list


@dataclass(frozen=True)
class LinkWords:
    """The words of one language that the sentence repair looks for, lower case."""

    labels: tuple[str, ...]  # "contact" in "Contact: j.doe@..."
    before: tuple[str, ...]  # prepositions and verbs that go with a link after them
    lead: tuple[str, ...]  # words that may stand with a link alone inside brackets
    joins: tuple[str, ...]  # words that join two links into one run
    introducers: tuple[str, ...]  # words before such a word in a bracket: "(found at ...)"
    pointers: tuple[str, ...]  # a sentence they start only points to the link: "See ... for"
    # common words that go on the sentence after a URL cut at a line end, never a path (#109)
    sentence_words: frozenset[str]
    purposes: frozenset[str]  # words that start a short purpose after a pointer: "for details"
    fillers: tuple[str, ...]  # words a pointer sentence may hold besides its links: "also"
    # words that open an access note going with the link before it: "(abgerufen am 3.5.2017)"
    access: tuple[str, ...] = ()
    # words whose full stop ends no sentence ("z. B.", "e.g."): filled from the lists below
    abbreviations: frozenset[str] = frozenset()
    chained: int = 1  # how many words of `before` in a row go with the link
    # the words that would read twice around a link removed between two of them: the join
    # words, and "nor" and "&", which join no run of links, as the citations step's
    # `join_words` (#628, #1286)
    doubled: tuple[str, ...] = ()
    # units of this language (plus signs left to the voice, such as "%" in English), matched
    # after a next-line number so "…/data.\n95 %" stays out of the link (#2260)
    units: re.Pattern[str] = re.compile(r"(?!)")


# Common English words that start the rest of a sentence, never a path segment (#109,
# D-449): after "https://x.org/" and a line break, "and more text" is the sentence again.
_SENTENCE_WORDS = frozenset((
    "a", "about", "after", "all", "also", "an", "and", "are", "as", "at", "be", "because",
    "been", "before", "being", "both", "but", "by", "can", "could", "did", "do", "does",
    "each", "either", "for", "from", "had", "has", "have", "he", "her", "here", "his", "how",
    "however", "i", "if", "in", "into", "is", "it", "its", "may", "might", "more", "most",
    "much", "must", "my", "neither", "no", "nor", "not", "now", "of", "on", "once", "only",
    "or", "other", "our", "she", "should", "since", "so", "some", "such", "than", "that",
    "the", "their", "them", "then", "there", "these", "they", "this", "those", "though",
    "thus", "to", "too", "under", "unless", "until", "up", "upon", "us", "was", "we", "were",
    "what", "when", "where", "whether", "which", "while", "who", "whom", "whose", "why",
    "will", "with", "within", "without", "would", "yet", "you", "your",
))  # fmt: skip

# ... and the German ones: "https://x.org/" cut at a line end, then "und mehr"
_SENTENCE_WORDS_DE = frozenset((
    "aber", "als", "also", "am", "an", "auch", "auf", "aus", "bei", "bis", "da", "dass", "dem",
    "den", "der", "des", "die", "dies", "diese", "diesem", "diesen", "dieser", "dieses",
    "doch", "dort", "durch", "ein", "eine", "einem", "einen", "einer", "eines", "er", "es",
    "für", "hat", "haben", "hier", "im", "in", "ist", "jedoch", "kann", "können", "man", "mit",
    "nach", "nicht", "noch", "nur", "ob", "oder", "sich", "sie", "sind", "so", "sowie", "um",
    "und", "unter", "vom", "von", "vor", "war", "waren", "weil", "welche", "wenn", "werden",
    "wie", "wir", "wird", "wurde", "wurden", "zu", "zudem", "zum", "zur", "über", "abrufbar",
    "erreichbar", "verfügbar", "zugänglich",
))  # fmt: skip

WORDS: dict[str, LinkWords] = {
    "en": LinkWords(
        labels=(
            "available at",
            "available from",
            "available online",
            "code",
            "contact",
            "correspondence",
            "corresponding author",
            "data",
            "doi",
            "e-mail",
            "email",
            "emails",
            "e-mails",
            "github",
            "home page",
            "homepage",
            "link",
            "links",
            "mail",
            "online",
            "project page",
            "project website",
            "repository",
            "software",
            "source code",
            "url",
            "urls",
            "web",
            "web page",
            "webpage",
            "website",
        ),
        before=(
            "at",
            "from",
            "on",
            "via",
            "in",
            "under",
            "to",
            # one entry, not `chained=2`, which would take any two words of this list: "a
            # link, as in https://..." reads "a link", as the German ", etwa" (#2123)
            "as in",
            "as",
            "see",
            "see also",
            "visit",
            "using",
            "through",
            "cf.",
            "here",
        ),
        lead=(
            "see also",
            "see",
            "cf.",
            "e.g.,",
            "e.g.",
            "at",
            "from",
            "via",
            "available at",
            "available from",
            "available online at",
            "online at",
            "online:",
            "url:",
            "doi:",
            "code:",
            "data:",
            "e-mail:",
            "email:",
            "website:",
        ),
        joins=(",", ";", "/", "and", "or", "&", ", and", ", or"),
        doubled=("and", "or", "nor", "&"),
        introducers=(
            "accessible",
            "archived",
            "available",
            "deposited",
            "downloadable",
            "found",
            "freely",
            "hosted",
            "located",
            "online",
            "publicly",
            "published",
            "released",
        ),
        pointers=("see also", "see", "visit", "cf."),
        sentence_words=_SENTENCE_WORDS,
        purposes=frozenset({"for", "to", "about", "regarding"}),
        fillers=("also",),
    ),
    "de": LinkWords(
        labels=(
            "abrufbar unter",
            "code",
            "daten",
            "datensatz",
            "datensätze",
            "doi",
            "e-mail",
            "e-mail-adresse",
            "e-mails",
            "email",
            "erreichbar unter",
            "github",
            "homepage",
            "internet",
            "internetseite",
            "kontakt",
            "korrespondenz",
            "korrespondenzadresse",
            "link",
            "links",
            "mail",
            "online",
            "online verfügbar",
            "programmcode",
            "projektseite",
            "quellcode",
            "repositorium",
            "repository",
            "software",
            "url",
            "urls",
            "verfügbar unter",
            "web",
            "webseite",
            "website",
        ),
        before=(
            "unter",
            "auf",
            "bei",
            "über",
            "via",
            "von",
            "aus",
            "an",
            "in",
            "siehe",
            "siehe auch",
            "vgl.",
            "s. auch",
            "s. a.",
            "s.a.",
            "s.",
            "z. b.",
            "z.b.",
            "etwa",
            "hier",
            "bzw.",
            "bzw",
        ),
        chained=2,
        lead=(
            "siehe auch",
            "siehe",
            "vgl. auch",
            "vgl.",
            "s. auch",
            "s. a.",
            "s.a.",
            "s.",
            "z. b.",
            "z.b.",
            "etwa",
            "unter",
            "auf",
            "bei",
            "via",
            "verfügbar unter",
            "abrufbar unter",
            "erreichbar unter",
            "online unter",
            "online:",
            "url:",
            "doi:",
            "code:",
            "daten:",
            "e-mail:",
            "email:",
            "webseite:",
            "website:",
        ),
        joins=(
            ",",
            ";",
            "/",
            "und",
            "oder",
            "sowie",
            "bzw.",
            "bzw",
            "&",
            ", und",
            ", oder",
            ", sowie",
            ", bzw.",
        ),
        doubled=("und", "oder", "sowie", "bzw.", "bzw", "noch", "&"),
        introducers=(
            "abrufbar",
            "einsehbar",
            "erhältlich",
            "erreichbar",
            "frei",
            "hinterlegt",
            "online",
            "öffentlich",
            "veröffentlicht",
            "verfügbar",
            "zugänglich",
        ),
        pointers=(
            "siehe auch",
            "siehe",
            "vgl. auch",
            "vgl.",
            "s. auch",
            "s. a.",
            "s.a.",
            "s.",
        ),
        sentence_words=_SENTENCE_WORDS_DE,
        purposes=frozenset({"für", "zu", "zum", "zur", "über", "bezüglich", "mit"}),
        fillers=("auch",),
        access=(
            "abgerufen am",
            "abgerufen",
            "abruf am",
            "abruf",
            "abrufdatum",
            "aufgerufen am",
            "aufgerufen",
            "besucht am",
            "letzter abruf am",
            "letzter abruf",
            "letzter zugriff am",
            "letzter zugriff",
            "stand",
            "zugegriffen am",
            "zugriff am",
            "zugriff",
            "zuletzt abgerufen am",
            "zuletzt abgerufen",
            "zuletzt aufgerufen am",
            "zuletzt aufgerufen",
            "zuletzt besucht am",
        ),
    ),
}


def _abbreviation_stops(language: str) -> frozenset[str]:
    """The dotted words of the language's abbreviation list and of the utterance cutter's,
    lower case, that end no sentence: a link after "z. B." or "e.g." starts none (#101)."""
    stops = set(ABBREVIATIONS.get(language, ()))
    for entry in abbreviations(language) or ():
        if entry.can_end_sentence:
            continue
        for form in entry.printed:
            stops.update(token.lower() for token in form.split() if token.endswith("."))
            if " " not in form and form.endswith("."):
                stops.add(form.lower())
    return frozenset(stops)


_EXTRA_UNIT_SIGNS = ("%", "€", "£", "$")


def _unit_pattern(language: str) -> re.Pattern[str]:
    """The unit forms of `wordlists.units(language)` (plus signs left to the voice, such as
    "%" in English), matched only where no letter, decimal digit or underscore follows so
    "95 %" and "5 m²" match while "95 %x" and "95 €uro" do not (#2260)."""
    listed = unit_list(language)
    forms: set[str] = set(_EXTRA_UNIT_SIGNS)
    if listed:
        forms.update(form for unit in listed.units if not unit.per_only for form in unit.printed)
    ordered = sorted(forms, key=len, reverse=True)
    return re.compile(rf"(?:{'|'.join(map(re.escape, ordered))})(?![^\W\d_]|[\d_])")


WORDS = {
    language: replace(
        row, abbreviations=_abbreviation_stops(language), units=_unit_pattern(language)
    )
    for language, row in WORDS.items()
}


def words_for(language: str) -> LinkWords:
    """The lead and join words of a language tag: its language's ("de-AT" reads as "de"),
    wherever links are found, so a step asking in the job's whole tag is told what this step
    removes (#1567); English for a language without its own."""
    return WORDS.get(language.split("-", 1)[0].lower(), WORDS["en"])


# top-level domains for a bare "host.tld/path" without "www." or a scheme
_TLDS = (
    "ai|app|at|au|be|ca|ch|cn|co|com|cz|de|dev|dk|edu|es|eu|fi|fr|gov|info|int|io|it|jp|kr|"
    "me|mil|net|nl|no|nz|org|pl|pt|ru|se|uk|us"
)
_URL_CHARS = r"[^\s<>\"“”‘’{}|\\^`]"
_START = re.compile(
    "|".join(
        [
            r"(?P<url>(?<![\w@/.-])(?:(?:https?|ftp)://|(?:https?|ftp):(?=[ \t]*\n\s*//)|www\.))",
            r"(?P<mailto>(?<![\w/.-])mailto:)",
            r"(?P<doi>(?<![\w/.-])(?:doi:\s?)?10\.\d{4,9}/)",
            r"(?P<arxiv>(?<![\w/.-])arxiv:\s?(?:\d{4}\.\d{4,5}|[a-z][a-z.-]*/\d{7})(?:v\d+)?)",
            r"(?P<mail>(?<![\w.+-])(?:\{[\w.+-]+(?:\s*,\s*[\w.+-]+)*\}|[\w+-]+(?:\.[\w+-]+)*)"
            # the top-level domain is all lower or all upper case: "x@ucla.edu.The end"
            r"@[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?-i:[a-z]{2,}|[A-Z]{2,}(?![a-z])))",
            rf"(?P<host>(?<![\w@/.-])(?:[a-z0-9-]+\.)+(?:{_TLDS})/)",
        ]
    ),
    re.IGNORECASE,
)
_KIND_NAMES = {
    "url": ("URL", "URLs"),
    "host": ("URL", "URLs"),
    "mailto": ("e-mail address", "e-mail addresses"),
    "mail": ("e-mail address", "e-mail addresses"),
    "doi": ("DOI", "DOIs"),
    "arxiv": ("arXiv identifier", "arXiv identifiers"),
}
_ENDS_NOTHING = "/-_~=&?#%"  # a URL cut after one of these goes on in the next line
_PATH_LIKE = re.compile(r"[/._\-=?#&%~\d]")  # a next-line word with one of these is address
_GAP_LINE_BREAK = re.compile(r"[ \t]*\n\s*")
_URL_TOKEN = re.compile(rf"{_URL_CHARS}+")
_SAME_LINE_SPACE = re.compile(r"[^\S\n]+")
_NEXT_WORD = re.compile(r"[^\W\d_]+")
_HAS_DOI = re.compile(r"10\.\d{4,9}/")
_TRAILING = ".,;:!?'\"’”*"  # punctuation at a URL's end belongs to the sentence
_PAIRS = {")": "(", "]": "[", ">": "<"}
_OPENERS = {opener: closer for closer, opener in _PAIRS.items()}
# an opening mark and its closing one: quotation marks, single ones, guillemets in English
# and German order, emphasis (#629, #835, #899, #837); the longest first where one holds another
_QUOTES = {
    "**": "**",
    '"': '"',
    "“": "”",
    "„": "“",
    "'": "'",
    "‘": "’",
    "‚": "‘",
    "«": "»",
    "»": "«",
    "‹": "›",
    "›": "‹",
    "*": "*",
}
_GUILLEMETS = {"«": "»", "»": "«", "‹": "›", "›": "‹"}
_OPENING_MARK = "|".join(re.escape(mark) for mark in _QUOTES)
_MARKS = re.escape("".join(sorted({sign for pair in _QUOTES.items() for sign in "".join(pair)})))
_CLOSING = ")]>" + "".join(sorted({sign for mark in _QUOTES.values() for sign in mark}))
# a mark before a run, maybe set apart by a space, and after it the sentence's punctuation
# and the closing mark: '"https://a.org/code."', "« https://a.org »" (#1245); a closing
# bracket the run left over stands inside too: '"https://a.org/code.)"' (#1301)
_MARK_BEFORE = re.compile(rf"(?<![\w{_MARKS}])(?P<mark>{_OPENING_MARK})(?P<gap>\s*)")
_MARK_AFTER = re.compile(r"[)\]]*(?P<punctuation>[.,;:!?]*)[)\]]*(?P<gap>\s*)")
_EMPHASIS = ("*", "**")  # marks that hold a run only when set close to it
_GAP_BEFORE_WORD = re.compile(r"\s+(?=[^\W\d_])")
_SPACE = re.compile(r"\s+")
_POINTER_WORDS = 6  # the most words after a link that a pointer sentence may have
# the marks that may close a quotation after a sentence's full stop, in English and German
# order and as guillemets: a pointer phrase after '«https://a.org.»' starts a sentence (#1301)
_CLOSERS = "\"'”’“‘„»«›‹"
_SENTENCE_START = re.compile(rf"(?:\A|[.!?][{_CLOSERS})\]]*\s+)\Z")
_AFTER_START = re.compile(r"[.!?,;:]+(?:\s+|\Z|(?=[A-Z\])\"'”’]))")
_STOP = re.compile(rf"[.!?](?=[{_CLOSERS})\]]*(?:\s|\Z))")  # the full stop ending a sentence
_LEADING_SPACE = re.compile(r"\s*")
_SENTENCE_END = re.compile(rf"[.!?][{_CLOSERS})\]]*\s+")
_LOOK_BACK = 300  # characters looked at before a link, so a long block costs linear time
_ABBREVIATION_REACH = 32  # characters before a full stop that hold an abbreviation
_CLOSERS_AFTER = re.compile(rf"[{_CLOSERS})\]]*")


@dataclass(frozen=True)
class _Link:
    start: int
    end: int
    kind: str
    printed_end: int = -1  # where the link as printed ends, if an access note follows it


class LinkStep(TextStep):
    """Remove URLs, DOIs, arXiv identifiers and e-mail addresses, repairing the sentence."""

    id = "links"
    languages = ("en", "de")
    category = Category.LINKS
    stage = Stage.INLINE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        words = words_for(context.language)
        edits = []
        # furniture goes whole and a placeholder's notice covers it (D-128), unless a table or
        # figure is read as a paragraph with its notice off (#487); read without the hidden
        # runs and the marks, as a second run reads (#434, #1492)
        for view in second_run(self.id, document, context).blocks():
            block = view.block
            if not block.text.strip():
                continue
            edits += view.edits(
                lambda read, index=view.index, block=block: link_edits(
                    index, read, block.kind, block.label, context.language, words
                )
            )
        return edits


def link_edits(
    index: int,
    text: str,
    kind: BlockKind,
    label: str = "",
    language: str = "en",
    words: LinkWords | None = None,
) -> list[Edit]:
    """This step's edits in the text of block `index`, of `kind` and `label`: what it
    proposes and, through `link_removals`, where other steps learn it removes text, so the
    two cannot drift apart. `words` default to the language's (`words_for`)."""
    if words is None:
        words = words_for(language)
    links = _with_access_notes(
        text, find_links(text, _after_label(text, kind, label), words), words
    )
    runs = _runs(links, text, words)
    if not runs:
        return []
    if _only_links(text, runs, label if kind is BlockKind.FOOTNOTE else "", words):
        printed = "; ".join(_printed(text, run) for run in runs)
        reason = f"the text holds nothing but links ({printed}) and is not read (TP-07)"
        return [Edit(Span(index, 0, len(text)), EditKind.REMOVE, reason, LinkStep.id)]
    edits = []
    claimed = 0  # where the previous removal ended: repairs never reach back over it
    sentence_at = -1  # ... if that removal started a sentence, so the next one does too
    position = 0
    while position < len(runs):
        run = runs[position]
        start, end, repair, closer, bare = _repair(text, run, words, claimed, sentence_at)
        position += 1
        # a repair that reaches over later runs takes them into the same edit
        while position < len(runs) and runs[position][0].start < end:
            end = max(end, runs[position][-1].end)
            end = _past_closing_mark(text, runs[position], end)
            run = run + runs[position]
            position += 1
        if len(run) > 1:
            repair = re.sub(r" it(?=[ ,])", " them", repair)
        at_start = _starts_sentence(text, start, sentence_at, words.abbreviations)
        stop = _AFTER_START.match(text, end) if at_start else None
        if stop and start > 0:
            # "Foo. https://x.org/a. Bar" reads "Foo. Bar": the punctuation after it goes
            end = stop.end()
            if not text[end - 1 : end].isspace() and end < len(text):
                # "Foo. https://x.org/a.)" reads "Foo.)": the space before goes instead
                start, _ = _with_space(text, start, start, claimed)
        else:
            start, end = _with_space(text, start, end, claimed)
            end = _whole_sentence(text, start, end, sentence_at, words.abbreviations)
            start, join = _dangling_join(text, start, end, claimed, words)
            repair += join
            end, join = _leading_join(text, start, end, words)
            repair += join
            if bare and not join:
                end, join = _join_after(text, start, end, words)
                repair += join
            if bare and not join:
                start, join = _join_before(text, start, end, claimed, words)
                repair += join
            if bare and not join:
                start, join = _join_between(text, start, end, claimed, words)
                repair += join
            following = runs[position][0].start if position < len(runs) else len(text)
            stop = _stop_after_abbreviation(text, start, end, following, words, language)
            if stop:
                # "Smith et al. https://x.org. Then" reads "Smith et al. Then", as a
                # printed "Smith et al. Then" does on any run (#258)
                end = stop
                repair += "; its full stop goes too, so no two full stops are read"
            glued = _glued(text, end)
            if text[start].isspace() and (
                glued in ("(", "[") or (text[end - 1] in _CLOSING and glued.isalnum())
            ):
                # "Text (see https://x.org)(more)" reads "Text (more)": the bracket glued
                # after the link's keeps the space before (#371), and so does one glued to
                # the link itself, "Text https://x.org/d(see the code)" (#2002); so does a
                # word glued after the link's closing mark, "Text <https://a.org>Smith"
                # reads "Text Smith" (#629), and after the single quotes, guillemets and
                # emphasis marks of #899 and #837
                start += 1
        if closer and closer[0] <= end:
            # the repair took the punctuation along ('"https://a.org/code." Then' at a
            # sentence start goes whole), so the closing mark goes with it in one edit
            end, closer = max(end, closer[1]), None
        noted = any(link.printed_end >= 0 for link in run)
        access = "; the access note after it goes too" if noted else ""
        edits.append(
            Edit(
                Span(index, start, end),
                EditKind.REMOVE,
                f"{_named(text, run)} not read{access}{repair} (TP-07)",
                LinkStep.id,
            )
        )
        if closer:
            edits.append(
                Edit(
                    Span(index, *closer),
                    EditKind.REMOVE,
                    f"{_named(text, run)} not read; the closing quotation mark after its "
                    "punctuation goes with it, the punctuation stays the sentence's (TP-07)",
                    LinkStep.id,
                )
            )
        claimed = closer[1] if closer else end
        sentence_at = end if at_start else -1
    return [
        replace(edit, span=Span(index, clear_of_soft_line_end(text, *spot), spot[1]))
        for edit in _tidied(text, edits)
        for spot in [(edit.span.start, edit.span.end)]
    ]


def _past_closing_mark(text: str, run: list[_Link], end: int) -> int:
    """`end`, or past the closing mark of marks that hold only `run`, a later run that a
    removal ending at `end` takes along with the punctuation inside those marks: 'See
    "https://a.org/a." and "https://b.org/b." Then' goes whole, the last '"' with it (#1301)."""
    before = text[max(0, run[0].start - _LOOK_BACK) : run[0].start]
    marked = _marks_around(text, before, run[-1].end, "(?!)")
    if marked is None or not marked.inside <= end < marked.closed:
        return end
    return marked.closed


def _with_access_notes(text: str, links: list[_Link], words: LinkWords) -> list[_Link]:
    """Each link with the access note right after it taken along: "https://x.org (abgerufen
    am 12.03.2020)" or "https://x.org, Zugriff am 3. Mai 2017" (German words only)."""
    pattern = _access_pattern(words)
    if pattern is None:
        return links
    result = []
    for number, link in enumerate(links):
        note = pattern.match(text, link.end)
        following = links[number + 1].start if number + 1 < len(links) else len(text)
        if note and note.end() <= following:
            link = replace(link, end=note.end(), printed_end=link.end)
        result.append(link)
    return result


_DATE = (
    r"(?:\d{1,2}\.\s?\d{1,2}\.\s?(?:\d{4}|\d{2})(?!\d)|\d{4}-\d{2}-\d{2}(?!\d)"
    r"|(?:\d{1,2}\.\s*)?[^\W\d_]+\.?\s+\d{4}(?!\d))"
)


@cache
def _access_pattern(words: LinkWords) -> re.Pattern[str] | None:
    """An access note after a link: in brackets with a number in it, or after a comma up
    to its date."""
    if not words.access:
        return None
    listed = "|".join(
        re.escape(word).replace(r"\ ", r"\s+")
        for word in sorted(words.access, key=len, reverse=True)
    )
    return re.compile(
        rf"\s*[(\[]\s*(?:{listed})(?!\w)[^()\[\]\d]{{0,40}}\d[^()\[\]]{{0,40}}[)\]]"
        # a note set off by commas takes its closing comma too ("…, abgerufen am 3.5.2017,
        # zeigt es", #256)
        rf"|\s*,\s*(?:{listed})(?!\w)\s*:?\s*{_DATE}(?:,(?=\s+[^\W\d_]))?",
        re.IGNORECASE,
    )


def _dangling_join(
    text: str, start: int, end: int, claimed: int, words: LinkWords
) -> tuple[int, str]:
    """A join word left with nothing after it goes too: "(vgl. Suchmaschinen und z. B.
    https://archive.org/)" reads "(vgl. Suchmaschinen)", not "(vgl. Suchmaschinen und)"."""
    if end < len(text) and text[end] not in ".,;:!?)]":
        return start, ""
    joins = [w for w in words.joins if w.rstrip(".").isalpha()]  # "und", "bzw."
    listed = "|".join(re.escape(w) for w in sorted(joins, key=len, reverse=True))
    window = max(claimed, start - _LOOK_BACK)
    left = re.search(rf"\s+({listed})\s*\Z", text[window:start], re.IGNORECASE)
    if not left or not text[window : window + left.start()].strip():
        return start, ""
    if text[window : window + left.start()].rstrip()[-1] in ".!?" and end < len(text):
        return start, ""  # "PLUE. and https://..." would leave "PLUE.." behind
    return window + left.start(), f'; "{left.group(1)}" before it goes too'


def _leading_join(text: str, start: int, end: int, words: LinkWords) -> tuple[int, str]:
    """A join word or separator that a removal right after a bracket's opening would leave
    at the bracket's edge goes too, as after a removed citation (#305): "(see
    https://example.org and Lee, 2019)" leaves "(Lee, 2019)", not "( and Lee, 2019)" (#337).

    A "/" goes only with white space on both sides ("(see https://example.org / Lee,
    2019)"): one glued to the address belongs to it (#371)."""
    if not re.search(r"[(\[]\s*\Z", text[max(0, start - _LOOK_BACK) : start]):
        return end, ""
    joins = sorted((w for w in words.joins if w != "/"), key=len, reverse=True)
    listed = "|".join(
        re.escape(w) + (r"(?!\w)" if w[-1:].isalpha() or w[-1:] == "." else "") for w in joins
    )
    after = re.compile(rf"(?:\s*({listed})|\s+(/)(?=\s))\s*(?=[^\s)\]])", re.IGNORECASE).match(
        text, end
    )
    if not after:
        return end, ""
    return after.end(), f'; "{after.group(1) or after.group(2)}" after it goes too'


def _stop_after_abbreviation(
    text: str, start: int, end: int, following: int, words: LinkWords, language: str
) -> int | None:
    """Where a removal ends that takes the link's full stop along: the link ends its
    sentence right after a full stop that `_repair` keeps, an abbreviation's ("et al.",
    "Fig.", "Abb."), so the script would show "et al.. Then" (#258). Not where the
    abbreviations step reads the abbreviation with its full stop ("u. a." as "unter
    anderem", "Fig. (https://x.org)." as "Figure"): the link's full stop then ends the
    sentence. Nor right before the next link (`following`, where it starts): a second run
    no longer sees that link, so it would read the abbreviation before what follows it.
    Whether that step reads the full stop is asked of its readings with every link still in
    the text: its own readings ask where this step removes text (#1116)."""
    if text[end : end + 1] != ".":
        return None
    if following < len(text) and not text[end + 1 : following].strip():
        return None
    low = max(0, start - _LOOK_BACK)
    kept = text[low:start].rstrip()
    if not kept.endswith("."):
        return None
    if ending_at(readings_of(BEFORE_LINKS, text, language), low + len(kept)) is not None:
        return None
    return end + 1


def _join_after(text: str, start: int, end: int, words: LinkWords) -> tuple[int, str]:
    """A join word right after a link that stood as the first item of a list goes too:
    "We thank https://x.org and Smith" reads "We thank Smith", not "We thank and Smith"
    (#257, D-668). Only after a word (a join word too: "Smith and https://x.org and Lee"
    reads "Smith and Lee"), only before a word with a capital (a name; in German also a
    noun), so "We use https://x.org and then run it" keeps its "and"; and only for a link
    removed alone: "downloaded it from https://x.org and ran it" keeps "and", as "from" went
    with the link."""
    kept = text[max(0, start - _LOOK_BACK) : start].rstrip()
    last = kept.split()[-1] if kept.split() else ""
    joins = [w for w in words.joins if w.isalpha()]  # "and", "or", "und", "oder"
    if not last[-1:].isalpha():
        return end, ""
    listed = "|".join(re.escape(w) for w in sorted(joins, key=len, reverse=True))
    after = re.compile(rf"\s*({listed})(?=\s+[^\W\d_])", re.IGNORECASE).match(text, end)
    if not after or not text[after.end() : after.end() + 8].lstrip()[:1].isupper():
        return end, ""
    return after.end(), f'; "{after.group(1)}" after it goes too'


def _join_before(
    text: str, start: int, end: int, claimed: int, words: LinkWords
) -> tuple[int, str]:
    """A join word right before a link that is the last item of a list goes too when words
    follow the link: "We thank Smith and https://x.org here" reads "We thank Smith here", "We
    thank Smith, Lee, and https://x.org here" reads "We thank Smith, Lee here" (#402,
    D-791). Where nothing or a punctuation mark follows the link, `_dangling_join` has
    taken the join word already. Only after a word with
    a capital that does not start the sentence (a name), as `_join_after` asks of the word
    after a link, so "It rains and https://x.org shows it" keeps its "and" where it joins
    clauses; and only for a link removed alone. In German every noun has a capital, so
    "Wir messen die Daten und https://x.org zeigt sie" loses its "und" too: the link was
    the clause's subject, so neither reading mends it (a known limit, pinned by a test)."""
    if end >= len(text):
        return start, ""
    joins = [w for w in words.joins if w.isalpha()]  # "and", "or", "und", "oder"
    listed = "|".join(re.escape(w) for w in sorted(joins, key=len, reverse=True))
    window = max(claimed, start - _LOOK_BACK)
    # the name may be glued after a bracket the citations step removes: "Text (Smith,
    # 2019)Lee and https://x.org here" reads "Text Lee here" (#629)
    left = re.search(
        rf"(?<![^\s)\]])([^\W\d_][\w’'-]*)(\s*,)?\s+({listed})\Z",
        text[window:start],
        re.IGNORECASE,
    )
    if not left or not left.group(1)[0].isupper():
        return start, ""
    if _starts_sentence(text, window + left.start(1), -1, words.abbreviations):
        return start, ""  # "And https://x.org shows it", "Smith and https://x.org": no list
    cut = window + left.end(1)
    return cut, f'; "{text[cut:start].strip()}" before it goes too'


def _join_between(
    text: str, start: int, end: int, claimed: int, words: LinkWords
) -> tuple[int, str]:
    """A join word right before a link goes too when another one follows the link: "Then it
    and https://x.org and more" reads "Then it and more", not "Then it and and more" (#628).
    Only for a link removed alone, and not where the join word starts the sentence: "And
    https://x.org and more" keeps it. A citation between the link and the second join word
    is the citations step's: it takes the first join word along once the link is gone."""
    listed = "|".join(re.escape(w) for w in sorted(words.doubled, key=len, reverse=True))
    if not re.compile(rf"\s+(?:{listed})(?![\w.])", re.IGNORECASE).match(text, end):
        return start, ""
    window = max(claimed, start - _LOOK_BACK)
    left = re.search(rf"\s+({listed})\s*\Z", text[window:start], re.IGNORECASE)
    if not left or not text[window : window + left.start()].strip():
        return start, ""
    if _starts_sentence(text, window + left.start(1), -1, words.abbreviations):
        return start, ""
    return window + left.start(), f'; "{left.group(1)}" before it goes too, as another follows it'


def _tidied(text: str, edits: list[Edit]) -> list[Edit]:
    """A comma or semicolon that several removals leave before a full stop goes with the
    first of them: "x, https://a.org (see https://b.org)." reads "x."."""
    kept_end, mark_at, first_after = 0, -1, 0
    spans = [[edit.span.start, edit.span.end] for edit in edits]
    for index, (start, end) in enumerate(spans):
        kept = text[max(kept_end, start - _LOOK_BACK) : start].rstrip()
        if kept:
            mark_at, first_after = max(kept_end, start - _LOOK_BACK) + len(kept) - 1, index
        if mark_at >= 0 and text[mark_at] in ",;" and text[end : end + 1] in (".", "!", "?"):
            spans[first_after][0] = min(spans[first_after][0], mark_at)
        kept_end = end
    return [
        replace(edit, span=Span(edit.span.block, start, end))
        for edit, (start, end) in zip(edits, spans, strict=True)
    ]


def _after_label(text: str, kind: BlockKind, label: str) -> int:
    """Where a footnote's text starts after the mark that opens it, so that a link set
    close to the mark ("5https://...") is found as if a space stood there (#36, D-278);
    0 for any other block."""
    lead = len(text) - len(text.lstrip())
    if kind is BlockKind.FOOTNOTE and label and text.startswith(label, lead):
        return lead + len(label)
    return 0


def find_links(text: str, after: int = 0, words: LinkWords | None = None) -> list[_Link]:
    """The links in a text, in order, never overlapping; the first `after` characters
    (a footnote's mark) are read as white space, so they hold no link and don't hide one.
    `words` gives the language's sentence words and unit forms for a URL cut at a line end
    (English if none)."""
    active = words or WORDS["en"]
    stops = active.abbreviations
    text = " " * after + text[after:]
    links: list[_Link] = []
    for match in _START.finditer(text):
        if links and match.start() < links[-1].end:
            continue
        kind = match.lastgroup or "url"
        if kind == "mail":
            end = match.end()
        elif kind == "arxiv":
            end = _trimmed(text, match.start(), match.end())
        else:
            end = _token_end(text, match.start(), match.end(), active)
            end = _trimmed(text, match.start(), _closed_before(text, match.start(), end))
            end = _trimmed(text, match.start(), _guillemet_closed(text, match.start(), end))
            cut = _trimmed(text, match.start(), _opened_inside(text, match.start(), end, stops))
            if _plausible(text, _Link(match.start(), cut, kind)):
                end = cut  # a bracket with no address before it is the address's ("http://(")
        if end > match.start():
            links.append(_Link(match.start(), end, kind))
    return [link for link in links if _plausible(text, link)]


def _plausible(text: str, link: _Link) -> bool:
    """False for a scheme or prefix with nothing after it ("https://" alone)."""
    body = _SPACE.sub("", text[link.start : link.end])
    if link.kind == "url":
        return bool(re.search(r"(?://|www\.)[^/\s]*[a-z0-9]", body, re.IGNORECASE))
    if link.kind == "mailto":
        return "@" in body
    if link.kind in ("doi", "host"):
        return len(body) > body.find("/") + 1
    return True


def _token_end(text: str, start: int, position: int, words: LinkWords) -> int:
    """Where the address starting at `start` ends, line breaks inside it joined."""
    end = position
    while True:
        token = _URL_TOKEN.match(text, end)
        if token:
            end = token.end()
        gap = _GAP_LINE_BREAK.match(text, end)
        if not gap:
            return end
        rest = _URL_TOKEN.match(text, gap.end())
        if not rest or not _continues(text, start, end, rest.group(), rest.end(), words):
            return end
        end = rest.end()


def _continues(text: str, start: int, end: int, word: str, word_end: int, words: LinkWords) -> bool:
    """True if a URL ending at `end` before a line break goes on with `word` (D-170)."""
    before = text[max(start, end - 8) : end]
    last = before[-1:]
    if last in _ENDS_NOTHING:
        # the rest of the address, unless a plain word that goes on the sentence (#109)
        plain = not _PATH_LIKE.search(word) and word.lower() in words.sentence_words
        return bool(re.match(r"[\w/.~%-]", word)) and not plain
    if last == ":":
        return bool(re.search(r"(?:https?|ftp):\Z", before, re.IGNORECASE)) and word.startswith(
            "//"
        )
    if last == ".":
        if not re.match(r"[a-z0-9]", word):
            return False
        if "/" in word:
            return True
        if not re.fullmatch(r"\d+[.,;:)\]]*", word):
            return False
        return _numeric_continuation(text, start, end, word, word_end, words)
    return False


def _numeric_continuation(
    text: str, start: int, end: int, word: str, word_end: int, words: LinkWords
) -> bool:
    """True if digits `word` on the line after an address ending in "." continue the address,
    not a quantity or a new sentence starting with a number (#2260, #2261)."""
    space = _SAME_LINE_SPACE.match(text, word_end)
    if not space:
        return True
    after = space.end()
    if word.isdigit() and words.units.match(text, after) is not None:
        return False  # "95 %", "5 mg", "95 €": a quantity, not the rest of the address
    following = _NEXT_WORD.match(text, after)
    if following is None:
        return True  # "95 %x", "95 €uro": no unit and no word starting a sentence
    numeric_address = _HAS_DOI.search(text, start, end) is not None or (
        end - start >= 2 and text[end - 2].isdigit()
    )
    if word.isdigit():
        # "12 patients were seen": a counted noun starts a sentence even after a DOI; after a
        # plain URL (".../data.\n12 of them") any word starts a new sentence, while a DOI or
        # numeric address ("doi.org/10.1000/abc.\n123 for more") joins before a sentence word
        return numeric_address and following.group().lower() in words.sentence_words
    # digits with trailing "." or "," ("12. Januar", "12, however", "2. See ..."): continue
    # only a DOI or numeric address, not a plain URL ending a sentence
    if word[-1] in ".,":
        return numeric_address
    return True


def _guillemet_closed(text: str, start: int, end: int) -> int:
    """`end`, or the closing guillemet that matches one opened right before the address, in
    either order ("»https://a.org«Smith", "«https://a.org»Smith", #837): a guillemet may stand
    in a path, so it ends the address only when one opens it."""
    closer = _GUILLEMETS.get(text[start - 1 : start]) if start else None
    if closer is None:
        return end
    cut = text.find(closer, start, end)
    return end if cut == -1 else cut


def _closed_before(text: str, start: int, end: int) -> int:
    """`end`, or the first closing bracket that closes a bracket opened before the address
    when another bracket or a word is glued after it: "(see https://example.org)(Smith,
    2019)" ends before ")(" (#326), "(see https://a.org)Smith" before ")Smith" (#629). A
    bracket glued after a later one wins over a word glued after an earlier one:
    "(see https://example.org/a)b)(more)" ends before ")(" (#371)."""
    depth = dict.fromkeys(_PAIRS, 0)
    word_at = -1  # the first closing bracket with a word glued after it
    for position in range(start, end):
        char = text[position]
        if char in _OPENERS:
            depth[_OPENERS[char]] += 1
        elif char in _PAIRS:
            glued = _glued(text, position + 1)
            if (
                depth[char] == 0
                and (glued in ("(", "[") or (glued.isalnum() and word_at < 0))
                and _open_before(text, start, _PAIRS[char])
            ):
                if glued in ("(", "["):
                    return position
                word_at = position
            depth[char] = max(0, depth[char] - 1)
    return word_at if word_at >= 0 else end


def _glued(text: str, position: int) -> str:
    """The character glued on at `position`, past characters that show nothing: a zero-width
    space after a closing bracket glues the word after it on as no space would (#2002)."""
    while position < len(text) and text[position] in INVISIBLE:
        position += 1
    return text[position : position + 1]


def _open_before(text: str, start: int, opener: str) -> bool:
    """True if a bracket `opener` before `start` is still open there (within the look-back)."""
    closer = _OPENERS[opener]
    depth = 0
    for char in reversed(text[max(0, start - _LOOK_BACK) : start]):
        if char == closer:
            depth += 1
        elif char == opener:
            if depth == 0:
                return True
            depth -= 1
    return False


def _opened_inside(text: str, start: int, end: int, stops: frozenset[str]) -> int:
    """`end`, or the first opening bracket glued inside the address that it does not close
    but the sentence does, later and after white space: "vgl. https://x.org/d(siehe
    https://x.org/c) stört" ends before "(siehe", as with a space before the bracket, so no
    lone ")" is left (#2002). A bracket closed inside stays ("https://x.org/d(v2)"), and so
    does one the sentence never closes ("https://x.org/d(v2 here."), one glued after a
    bracket that closes one opened before the address, which `_closed_before` judges (#326; not
    "https://x.org/d[2](Smith, 2019)", #2860), and one inside a bracket of its
    kind opened before the address, whose closer may be that bracket's: "(see
    https://x.org/a(Smith, 2019)" keeps "(Smith" (D-630). Only the first open bracket is
    looked at, so each address costs one look ahead."""
    unclosed: dict[str, list[int]] = {opener: [] for opener in _OPENERS}
    own = set()  # the closing brackets of the address's own
    for position in range(start, end):
        char = text[position]
        if char in _OPENERS:
            unclosed[char].append(position)
        elif char in _PAIRS and unclosed[_PAIRS[char]]:
            unclosed[_PAIRS[char]].pop()
            own.add(position)
    open_at = [(stack[0], len(stack)) for stack in unclosed.values() if stack]
    if not open_at:
        return end
    at, depth = min(open_at)
    if (text[at - 1] in _PAIRS and at - 1 not in own) or _open_before(text, start, text[at]):
        return end
    return at if _closed_later(text, end, text[at], depth, stops) else end


def _closed_later(text: str, end: int, opener: str, depth: int, stops: frozenset[str]) -> bool:
    """True if the `depth` brackets `opener` still open at `end` close after white space
    before the sentence ends (a full stop after one of `stops` ends none), within the
    look-back's length so a long block costs linear time."""
    closer = _OPENERS[opener]
    spaced = False
    for position in range(end, min(len(text), end + _LOOK_BACK)):
        char = text[position]
        spaced = spaced or char.isspace()
        if char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return spaced
        elif _STOP.match(text, position) and not _ends_abbreviation(
            text[max(0, position - _ABBREVIATION_REACH) : position + 1], stops
        ):
            # the closing brackets right after the sentence's full stop still close in it
            tail = _CLOSERS_AFTER.match(text, position + 1)
            for sign in tail.group() if tail else "":
                depth += (sign == opener) - (sign == closer)
                if depth == 0:
                    return spaced
            return False
    return False


def _trimmed(text: str, start: int, end: int) -> int:
    """`end` without the sentence's punctuation and unmatched closing brackets."""
    while end > start:
        last = text[end - 1]
        if last in _TRAILING or last.isspace():
            end -= 1
        elif last in _PAIRS:
            inside = text[start:end]
            if inside.count(_PAIRS[last]) >= inside.count(last):
                break
            end -= 1
        else:
            break
    return end


def _runs(links: list[_Link], text: str, words: LinkWords) -> list[list[_Link]]:
    """Neighbouring links joined by a comma, "and", "or" or "/" form one run."""
    runs: list[list[_Link]] = []
    for link in links:
        if runs and _joined(text, runs[-1][-1], link, words):
            runs[-1].append(link)
            continue
        runs.append([link])
    return runs


class _Wrap(NamedTuple):
    """Marks or brackets holding one link alone: where the opening mark starts, where
    punctuation inside a closing mark starts and ends (equal if none), where the closing mark
    ends, whether it is a parenthetical bracket "(...)", and whether it is a bracket."""

    start: int
    punctuation: int
    inside: int
    end: int
    parenthetical: bool = False
    bracket: bool = False


def _own_wrap(text: str, link: _Link, claimed: int = 0) -> _Wrap | None:
    """Marks (quotes, guillemets, emphasis) or "(…)" / "<…>" brackets holding `link` alone,
    with no lead words, or None (#2204)."""
    low = max(claimed, link.start - _LOOK_BACK)
    before = text[low : link.start]
    marked = _marks_around(text, before, link.end, "(?!)")
    if marked is not None:
        return _Wrap(low + marked.opened, marked.punctuation, marked.inside, marked.closed)
    opened = re.search(r"([(<])\s*\Z", before)
    if opened is not None:
        closing = ")" if opened.group(1) == "(" else ">"
        closed = re.compile(rf"\s*{re.escape(closing)}").match(text, link.end)
        if closed is not None:
            return _Wrap(
                low + opened.start(),
                link.end,
                link.end,
                closed.end(),
                parenthetical=opened.group(1) == "(",
                bracket=True,
            )
    return None


def _joined(text: str, first: _Link, second: _Link, words: LinkWords) -> bool:
    """True if `first` and `second` belong to one run: nothing or a join word between them,
    also after a full stop that ends no sentence, as a lower-case join word shows
    ("https://a.org/a. and https://b.org/b"), and also where either or both stand alone in
    their own marks or "(…)" / "<…>" brackets ('"https://a.org/a." and https://b.org/b.',
    '(https://a.org/a) and https://b.org/b'), so no lone join word is left (#2123, #2204)."""
    gap = _SPACE.sub(" ", text[first.end : second.start]).strip().lower()
    # "https://a.org/a; and https://b.org/b": the mark goes with the join word (#2746)
    if gap in ("", *words.joins) or (gap[:2] in (", ", "; ") and gap[2:] in words.joins):
        return True
    gap = text[first.end : second.start]
    stop = re.fullmatch(r"\.\s+(\S+)\s+", gap)
    if stop and stop[1][0].islower() and stop[1] in words.joins:
        return True
    w1 = _own_wrap(text, first)
    w2 = _own_wrap(text, second)
    if w1 is None and w2 is None:
        return False
    left_end = w1.end if w1 is not None else first.end
    right_start = w2.start if w2 is not None else second.start
    if left_end > right_start:
        return False
    between = text[left_end:right_start]
    if w1 is None:
        stop = re.fullmatch(r"\.\s+(\S+)\s+", between)
        if stop and stop[1][0].islower() and stop[1] in words.joins:
            return True
    join_text = _SPACE.sub(" ", between).strip()
    if not join_text or join_text.lower() not in words.joins:
        return False
    return not (
        w1 is not None
        and text[w1.punctuation : w1.inside] in (".", "!", "?")
        and join_text[0].isupper()
    )


def _only_links(text: str, runs: list[list[_Link]], label: str, words: LinkWords) -> bool:
    """True if nothing but links, punctuation, the words that join or lead to links ("and",
    "see", "z. B."), a label right before a link ("Contact:") and the footnote's label is in
    the text."""
    rest = []
    cursor = 0
    for run in runs:
        # a label goes with the link right after it (rule 2), so it is no more read than a
        # lead word: a note "Corresponding author: a@b.org" reads no lone "Footnote." (#2045)
        rest.append(_label_before_link(words).sub("", text[cursor : run[0].start]))
        cursor = run[-1].end
    rest.append(text[cursor:])
    left = "".join(rest).strip()
    if label and left.startswith(label):
        left = left[len(label) :]
    left = _link_words(words).sub(" ", left)
    return all(unicodedata.category(char)[0] in "PZ" or char.isspace() for char in left)


@cache
def _link_words(words: LinkWords) -> re.Pattern[str]:
    """The words that join or lead to links, as whole words in any case."""
    found = {w for w in (*words.joins, *words.lead, *words.pointers) if any(c.isalpha() for c in w)}
    listed = "|".join(
        re.escape(w.strip(" ,")).replace(r"\ ", r"\s*")
        for w in sorted(found, key=len, reverse=True)
    )
    return re.compile(rf"(?<!\w)(?:{listed})(?!\w)", re.IGNORECASE)


class _Repair(NamedTuple):
    """The span to remove for a run and what the reason says about the repair; `closer` is a
    closing mark the sentence's punctuation keeps apart from the run ('"https://a.org."'),
    which goes in an edit of its own so that the punctuation stays. `bare` is true when no
    lead word, preposition, label, colon or parenthetical bracket went with the run."""

    start: int
    end: int
    note: str
    closer: tuple[int, int] | None = None
    bare: bool = False


def _wrap_note(wraps: tuple[_Wrap, ...]) -> str:
    """What the reason says for marks or brackets around the ends of a multi-link run."""
    has_quotes = any(not wrap.bracket for wrap in wraps)
    has_brackets = any(wrap.bracket for wrap in wraps)
    if has_quotes and has_brackets:
        return "; the quotation marks and brackets around it go too"
    if has_brackets:
        return "; the brackets around it go too"
    return "; the quotation marks around it go too"


def _repair(
    text: str, run: list[_Link], words: LinkWords, claimed: int, sentence_at: int = -1
) -> _Repair:
    """The span to remove for a run, and what the reason says about the repair; where the
    marks around the run also hold the sentence's punctuation, the closing mark the edit
    leaves after it, which goes in a second edit so that the punctuation stays."""
    end = run[-1].end
    if len(run) > 1:
        w1 = _own_wrap(text, run[0], claimed)
        w2 = _own_wrap(text, run[-1], claimed)
        if w1 is not None or w2 is not None:
            wraps = tuple(wrap for wrap in (w1, w2) if wrap is not None)
            note = _wrap_note(wraps)
            outer_start = w1.start if w1 is not None else run[0].start
            parenthetical = any(wrap.parenthetical for wrap in wraps)
            if (
                w2 is not None
                and w2.inside > w2.punctuation
                and not (
                    text[w2.punctuation : w2.inside] == "."
                    and _sentence_goes_on(text, w2.end, words)
                )
            ):
                found = _repair_span(
                    text, outer_start, w2.punctuation, words, claimed, sentence_at, marks=False
                )
                return _Repair(
                    found.start,
                    found.end,
                    note + found.note,
                    (w2.inside, w2.end),
                    bare=found.bare and not parenthetical,
                )
            outer_end = w2.end if w2 is not None else end
            if (
                w2 is None
                and text[outer_end : outer_end + 1] == "."
                and _sentence_goes_on(text, outer_end + 1, words)
            ):
                outer_end += 1
            found = _repair_span(text, outer_start, outer_end, words, claimed, sentence_at)
            return _Repair(
                found.start,
                found.end,
                note + found.note,
                found.closer,
                bare=found.bare and not parenthetical,
            )
    if text[end : end + 1] == "." and _sentence_goes_on(text, end + 1, words):
        end += 1
    return _repair_span(text, run[0].start, end, words, claimed, sentence_at)


def _sentence_goes_on(text: str, position: int, words: LinkWords) -> bool:
    """True if a lower-case word of the sentence follows a full stop that ends at `position`,
    so it ends no sentence ("available at https://a.org/x. for everyone", #899). The next
    link is no such word ("x.org/a. https://b.org"), nor a pointer phrase with a link of its
    own, which goes whole as a sentence ("https://a.org. see https://b.org. Then", #1230)."""
    gap = _GAP_BEFORE_WORD.match(text, position)
    if gap is None:
        return False
    word = gap.end()
    if not text[word].islower() or _START.match(text, word):
        return False
    pointer = _pointer_phrase(words).match(text, word)
    return pointer is None or _START.match(text, pointer.end()) is None


class _Marks(NamedTuple):
    """Marks that hold only a run: where the opening one starts in the text before the run,
    where the sentence's punctuation inside the closing one starts and ends, where the closing
    one ends, and whether no lead words stood inside the opening mark."""

    opened: int
    punctuation: int
    inside: int
    closed: int
    bare: bool = False


def _marks_around(text: str, before: str, end: int, introduced: str) -> _Marks | None:
    """The marks that hold only a run ending at `end` and lead words, or None. A quotation
    mark or guillemet may stand apart by a space, as Swiss and French typography sets a
    guillemet ("« https://a.org »") and some texts a quotation mark (#1301); punctuation
    stands inside the closing mark in American style ('"https://a.org/code."', #1245),
    maybe beside a closing bracket the run left over."""
    opened = re.search(rf"{_MARK_BEFORE.pattern}(?:{introduced}\s+)?\Z", before, re.IGNORECASE)
    if opened is None:
        return None
    mark = opened["mark"]
    after = _MARK_AFTER.match(text, end)
    if after is None or ((opened["gap"] or after["gap"]) and mark in _EMPHASIS):
        return None
    closer = _QUOTES[mark]
    if text[after.end() : after.end() + len(closer)] != closer:
        return None
    return _Marks(
        opened.start(),
        after.start("punctuation"),
        after.end("punctuation"),
        after.end() + len(closer),
        bare=opened.end("gap") == len(before),
    )


@cache
def _pointer_phrase(words: LinkWords) -> re.Pattern[str]:
    """A pointer word and the space after it: "see ", "siehe auch "."""
    listed = "|".join(re.escape(word) for word in sorted(words.pointers, key=len, reverse=True))
    return re.compile(rf"(?:{listed})\s+", re.IGNORECASE)


def _repair_span(
    text: str,
    start: int,
    end: int,
    words: LinkWords,
    claimed: int,
    sentence_at: int = -1,
    marks: bool = True,
) -> _Repair:
    """The span to remove for what runs from `start` to `end`, and what the reason says;
    `marks` false once the marks around it are part of it."""
    before = text[max(claimed, start - _LOOK_BACK) : start]
    first_claimed = claimed
    claimed = max(claimed, start - _LOOK_BACK)  # positions in `before` count from here
    # 1. a bracket that holds only the run and lead words
    leads = "|".join(re.escape(lead) for lead in sorted(words.lead, key=len, reverse=True))
    befores = "|".join(re.escape(word) for word in sorted(words.before, key=len, reverse=True))
    # "(see https://...)", "(available at https://...)", "(found at https://...)"
    words_before = "|".join(re.escape(word) for word in words.introducers)
    introduced = rf"(?:{leads}|(?:(?:{words_before})\s+){{0,2}}(?:{befores}))"
    opened = re.search(rf"([(\[<])\s*(?:{introduced}\s*)?\Z", before, re.IGNORECASE)
    if opened:
        closing = {"(": ")", "[": "]", "<": ">"}[opened.group(1)]
        closed = re.compile(rf"\s*{re.escape(closing)}").match(text, end)
        if closed:
            stop = closed.end()
            # "shown in [https://...], it" reads "shown, it", not "shown in, it"
            word = re.search(
                rf"(?<![\w.-])({befores})\s*\Z",
                text[claimed : claimed + opened.start()],
                re.IGNORECASE,
            )
            if word and re.compile(r"[.,;:!?]|\Z").match(text, stop):
                return _Repair(
                    claimed + word.start(),
                    stop,
                    f'; the brackets around it and "{word.group(1)}" before them go too',
                )
            angle_bare = opened.group(1) == "<" and not before[opened.start() + 1 :].strip()
            return _Repair(
                claimed + opened.start(), stop, "; the brackets around it go too", bare=angle_bare
            )
    # ... and marks that hold only the run and lead words, set close to them, go with it:
    # '"https://a.org"Smith' reads "Smith", not '""Smith' (#629); with no word glued after
    # them the sentence is repaired as for a bare link: "available at 'https://a.org' for
    # everyone" is "available for everyone" (#899, ruled by Colin on 26 Nov 2026)
    marked = _marks_around(text, before, end, introduced) if marks else None
    if marked:
        opened_at, closed_at = claimed + marked.opened, marked.closed
        punctuation, inside = marked.punctuation, marked.inside
        note = "; the quotation marks around it go too"
        if text[closed_at : closed_at + 1].isalnum():
            return _Repair(opened_at, closed_at, note)
        if inside > punctuation and not (
            text[punctuation:inside] == "." and _sentence_goes_on(text, closed_at, words)
        ):
            # '"https://a.org/code." Then' reads "Then" after the sentence's own full stop,
            # as after a bare link, so the closing mark goes on its own (#1245), with a
            # closing bracket the run left over: '"https://a.org/code.)" Then' (#1301)
            found = _repair_span(
                text, opened_at, punctuation, words, first_claimed, sentence_at, marks=False
            )
            return _Repair(
                found.start,
                found.end,
                note + found.note,
                (inside, closed_at),
                bare=found.bare and marked.bare,
            )
        found = _repair_span(
            text, opened_at, closed_at, words, first_claimed, sentence_at, marks=False
        )
        return _Repair(found.start, found.end, note + found.note, bare=found.bare and marked.bare)
    # 2. a label before it, maybe with a pointer: "Code: https://...", "Code: see https://..."
    labels = "|".join(re.escape(label) for label in sorted(words.labels, key=len, reverse=True))
    pointers = "|".join(re.escape(word) for word in sorted(words.pointers, key=len, reverse=True))
    labelled = re.search(
        rf"(?<![\w-])(?P<label>(?:{labels})\s*\*?\s*:)\s*(?:(?:{pointers})\s+)?\Z",
        before,
        re.IGNORECASE,
    )
    if labelled:
        label_start = claimed + labelled.start()
        name = _SPACE.sub(" ", labelled.group("label"))
        stop = (
            _only_pointers_after(text, end, words)
            if _starts_sentence(text, label_start, sentence_at, words.abbreviations)
            else None
        )
        if stop is not None:
            return _Repair(label_start, stop, f'; with the label "{name}" the whole sentence goes')
        return _Repair(label_start, end, f'; the label "{name}" goes too')
    # 3. a colon right before it
    colon = re.search(r":\s*\Z", before)
    if colon:
        return _Repair(claimed + colon.start(), end, "; the colon before it goes too")
    # 4. a preposition or verb right before it
    # German chains two: "z. B. unter https://...", "siehe z. B. https://..." (#256)
    chain = rf"(?:{befores})(?:\s+(?:{befores})){{0,{words.chained - 1}}}"
    word = re.search(rf"(?<![\w.-])({chain})\s+\Z", before, re.IGNORECASE)
    first = re.match(befores, word.group(1), re.IGNORECASE) if word else None
    if word and first and re.fullmatch(pointers, first.group(), re.IGNORECASE):
        pointed = _pointer(text, claimed + word.start(), end, first.group(), words, sentence_at)
        if pointed:
            return _Repair(*pointed)
    if word:
        return _Repair(
            claimed + word.start(),
            end,
            f'; "{word.group(1)}" before it goes too, so the sentence still reads',
        )
    return _Repair(start, end, "", bare=True)


def _pointer(
    text: str, start: int, end: int, word: str, words: LinkWords, sentence_at: int = -1
) -> tuple[int, int, str] | None:
    """A sentence or bracket that a pointer word starts only points to the link: it goes whole.

    "See https://... for details." and "(see https://... for the code)" are not read at all.
    Only a short rest qualifies: a longer one may say more than where the link leads.
    """
    if _starts_sentence(text, start, sentence_at, words.abbreviations):
        ending = _STOP.search(text, end)
        stop = ending.end() if ending else len(text)
        if _short(text[end:stop], words):
            return (
                start,
                stop,
                f'; "{word}" starts a sentence that only points to it, so the sentence goes whole',
            )
    window = max(0, start - _LOOK_BACK)
    opened = re.search(r"([(\[])\s*\Z", text[window:start])
    if opened:
        closing = {"(": ")", "[": "]"}[opened.group(1)]
        closed = re.compile(rf"[^()\[\]]*?{re.escape(closing)}").match(text, end)
        if closed and _short(text[end : closed.end() - 1], words):
            return (
                window + opened.start(),
                closed.end(),
                f'; "{word}" starts a bracket that only points to it, so the bracket goes whole',
            )
    return None


def _only_pointers_after(text: str, end: int, words: LinkWords) -> int | None:
    """The end of the sentence if after the link it holds only more links and the words
    that join or point to them ("Contact: a@b.org or see https://c.org/x."), else None."""
    ending = _STOP.search(text, end)
    stop = ending.end() if ending else len(text)
    if stop - end > _LOOK_BACK:
        return None
    return stop if _link_words_only(text[end:stop], words) else None


def link_removals(
    text: str, kind: BlockKind, label: str = "", language: str = "en"
) -> list[tuple[int, int]]:
    """Where this step removes text in a block: its edits' spans, in order."""
    return [(edit.span.start, edit.span.end) for edit in link_edits(0, text, kind, label, language)]


def only_links_before(text: str, position: int, language: str = "en") -> bool:
    """True if the sentence before `position` holds links and nothing but the words that
    lead to or join them, all of which this step removes: what follows then starts the
    sentence ("https://x.org/a, (Smith, 2020)." -- the citation takes the full stop after
    it, not the comma the link's removal already took, #101)."""
    window = max(0, position - _LOOK_BACK)
    before = text[window:position]
    words = words_for(language)
    ends = [
        end
        for end in _SENTENCE_END.finditer(before)
        if not _ends_abbreviation(before[: end.start() + 1], words.abbreviations)
    ]
    if window > 0 and not ends:
        return False
    stretch = before[ends[-1].end() :] if ends else before
    # a label that starts the sentence goes with the link after it ("Online: https://x.org
    # (Smith, 2019).", #1493)
    links = find_links(stretch, words=words)
    label = _leading_label(words).match(stretch)
    if label and links and links[0].start == label.end():
        stretch = stretch[label.end() :]
    return bool(links) and _link_words_only(stretch, words)


@cache
def _leading_label(words: LinkWords) -> re.Pattern[str]:
    """A label and its colon at the start of a text, maybe with a pointer after it, up to
    what follows: the links step removes them with a link that follows right there
    ("Contact: j.doe@x.org", "Code: see https://x.org")."""
    labels = "|".join(re.escape(label) for label in sorted(words.labels, key=len, reverse=True))
    pointers = "|".join(re.escape(word) for word in sorted(words.pointers, key=len, reverse=True))
    return re.compile(rf"\s*(?:{labels})\s*\*?\s*:\s*(?:(?:{pointers})\s+)?", re.IGNORECASE)


@cache
def _label_before_link(words: LinkWords) -> re.Pattern[str]:
    """`_leading_label` at the end of the text before a link, as rule 2 takes it."""
    return re.compile(rf"(?<![\w-]){_leading_label(words).pattern}\Z", re.IGNORECASE)


def only_links_after(text: str, position: int, language: str = "en") -> bool:
    """True if the sentence after `position` holds links and nothing but the words that
    join or point to them: this step removes them with the punctuation before them, so a
    removal ending at `position` leaves that punctuation alone ("(Smith, 2020),
    https://x.org/a.", #101)."""
    words = words_for(language)
    ending = _STOP.search(text, position, position + _LOOK_BACK)
    rest = text[position : ending.start() if ending else position + _LOOK_BACK]
    return bool(find_links(rest, words=words)) and _link_words_only(rest, words)


def without_links(text: str, language: str = "en") -> str:
    """The text with each link blanked out (one space in its place)."""
    return _without_links(text, words_for(language))


def _without_links(rest: str, words: LinkWords) -> str:
    for link in reversed(find_links(rest, words=words)):
        rest = rest[: link.start] + " " + rest[link.end :]
    return rest


def _link_words_only(rest: str, words: LinkWords) -> bool:
    """True if, links left out, the text holds only words that join or point to links."""
    allowed = {*words.joins, *words.before, *words.pointers, *words.lead, *words.fillers}
    return all(word in allowed for word in _words(_without_links(rest, words)))


def _short(rest: str, words: LinkWords) -> bool:
    """What follows a pointer and its link: nothing, more links and their words ("and also
    www.b.org/y"), or a short purpose and no clause ("for details", "to learn more")."""
    if len(rest) > _LOOK_BACK:
        return False
    bare = _without_links(rest, words)
    allowed = {*words.joins, *words.before, *words.pointers, *words.lead, *words.fillers}
    left = _words(bare)
    while left and left[0] in allowed:  # "(or www.b.org/x) for details"
        left.pop(0)
    if not left:
        return True
    return (
        len(left) <= _POINTER_WORDS
        and left[0] in words.purposes
        and not re.search(r"[,;:]|[.!?]\s", bare)
    )


def _words(text: str) -> list[str]:
    """The words of a text, lower case, without punctuation."""
    return re.sub(r"[^\w\s.-]|(?<!\w)[.-]|[.-](?!\w)", " ", text).lower().split()


def _with_space(text: str, start: int, end: int, claimed: int) -> tuple[int, int]:
    """Take the white space before the removal along, or after it at the start of a block.

    A comma or semicolon left before a full stop, another comma or a closing bracket goes
    too: "(Smith, 2019, https://...)" reads "(Smith, 2019)".
    """
    space_start = start
    while space_start > claimed and text[space_start - 1].isspace():
        space_start -= 1
    if space_start > claimed or (space_start == claimed and claimed > 0):
        start = space_start
        if (
            start > claimed
            and text[start - 1] in ",;"
            and text[end : end + 1] in (".", ",", ";", ")", "]")
        ):
            start -= 1
            while start > claimed and text[start - 1].isspace():
                start -= 1
    # `leading` is never None: \s* matches at any position
    elif (leading := _LEADING_SPACE.match(text)) and leading.end() >= space_start:
        start = 0 if claimed == 0 else space_start
        while end < len(text) and text[end].isspace():
            end += 1
    return start, end


def _whole_sentence(
    text: str, start: int, end: int, sentence_at: int = -1, stops: frozenset[str] = frozenset()
) -> int:
    """A removal that starts a sentence takes the punctuation right after it along.

    "https://x.org/a. Then" reads "Then", not ". Then"; "https://x.org/a, then" reads "then".
    """
    if not _starts_sentence(text, start, sentence_at, stops):
        return end
    stop = _AFTER_START.match(text, end)
    return stop.end() if stop else end


def _starts_sentence(
    text: str, position: int, sentence_at: int = -1, stops: frozenset[str] = frozenset()
) -> bool:
    """True at the start of the block or after a sentence end; also right after a removal
    that started a sentence (`sentence_at`, where that removal ended). The full stop of one
    of `stops` ("z. B.", "e.g.") ends no sentence (#256)."""
    if 0 <= sentence_at <= position and not text[sentence_at:position].strip():
        return True
    window = max(0, position - _LOOK_BACK)
    before = text[window:position]
    if window == 0 and not before.strip():
        return True
    if not (_SENTENCE_START.search(before) and before.strip()):
        return False
    return not _ends_abbreviation(before.rstrip(), stops)


def _ends_abbreviation(before: str, stops: frozenset[str]) -> bool:
    """True if `before` ends with one of `stops` ("... z. B.", "(e.g.")."""
    words = before.rstrip(_CLOSERS + ")]").split()
    return bool(words) and words[-1].lstrip("\"'“‘([").lower() in stops


def _printed(text: str, run: list[_Link]) -> str:
    """The links of a run as printed: line breaks inside an address dropped (D-175)."""
    shown = []
    for link in run:
        raw = text[link.start : link.end if link.printed_end < 0 else link.printed_end]
        shown.append(_SPACE.sub(" ", raw).strip() if "mail" in link.kind else _SPACE.sub("", raw))
    return " and ".join(f'"{link}"' for link in shown)


def _named(text: str, run: list[_Link]) -> str:
    """What the reason calls the run: 'URL "https://..." is' or 'links "a" and "b" are'."""
    kinds = {_KIND_NAMES[link.kind] for link in run}
    if len(run) == 1:
        return f"{_KIND_NAMES[run[0].kind][0]} {_printed(text, run)} is"
    name = next(iter(kinds))[1] if len(kinds) == 1 else "links"
    return f"{name} {_printed(text, run)} are"
