# ruff: noqa: RUF001, RUF002, RUF003  (dashes, quotes and symbols are meant as papers print them)
"""Citations are not read where they are asides, and read briefly where the sentence needs
them (TP-03, TP-04, K2; D-171 to D-173).

Numeric citations are square brackets of whole numbers, lists and ranges ("[12]", "[2–6, 16, 17]"),
never glued to a word ("Tr[ρ]") and never after a maths or statistics sign or word ("∈ [0, 1]", "CI
[1, 3]", "CI: [1, 3]"), nor joined on to such a bracket ("CIs [1, 3] and [2, 4]", D-450). An aside
is removed; a citation that is part of the sentence ("discussed in [26].", "Refs. [53, 58]", "[12]
showed") is read as "reference 26", "references 53 and 58"; a bracket holding only lead words and
citations ("(see also [48, 135])") goes whole. Citations side by side or joined by ",", ";" or "and"
are one subject at a sentence start or after a ";" that an aside or no citation stands before, if a
lower-case word follows them ("[1]; [2] showed" reads "References 1 and 2 showed", "It holds [1];
[2] shows more" "It holds; reference 2 shows more"); after a citation that is read ";" joins the
next one as "," does ("In [1]; [2], it", #2151), unless the words before are a clause and a
lower-case word follows: "shown in [1]; [2] shows more" reads "shown in reference 1; reference 2
shows more", #2581). A comma word may open the subject's clause ("however, [2] disagrees"), where
what follows can be a verb (#2580), and so may a phrase that ends with a comma ("In 2019, [2]
showed", "In contrast to [1], [2] shows", #2591) or a conjunction ("While [1] uses", #2597). A
heading made only of citations names its section by them: each is read as needed ("References 1, 2
and 3", "Smith"; #1281), and so does one made only of a bracket of lead words around them, which go
("(see [1])" reads "Reference 1", #2152).
Alphanumeric keys ("[MH17]", "[Knu84]", "[GKL+19]"; #254, D-646) are read the same way, a needed key
as printed ("reference MH17", "Quelle MH17"), but only where the document prints each key of the
bracket as an entry's label at a line's start ("[MH17] Maass, M.: …"), so that names of things
shaped like keys ("[Mn12] clusters", "[EU27]") stay as printed (#377); look-alikes ("[PM10]") stay
as printed in any case.

Author-year citations are brackets whose every ";"-part is a citation: optional lead words ("see",
"e.g.,"), authors (names joined by ",", "and", "&", each maybe with "et al."), years ("2016a,b", "in
press") and locators (", p. 8", ", Chapter 9"). Such a bracket goes, round or square ("[Smith et al.
2019]", ACM's style; #1307); in a mixed round bracket only the citation parts go ("(RNNGs; Dyer et
al., 2016)" reads "(RNNGs)"), a mixed square one stays as printed; used as the subject ("(Dasigi et
al., 2019) note that") its names stay, and so they do as the object of a citing verb ("extends (Lee,
2018)"; "extends [12]" reads "reference 12"; #1426), but not after a German participle or a
dependent clause's verb. A bracket of years right after a name is a narrative citation ("Smith
(2019) shows"): only the bracket goes, so the names stay (TP-04); after an article the word names a
thing, not an author ("the Olympics (2016)", D-448), unless "et al." or a second author shows a
citation. A bracket of lead words and a narrative citation goes whole ("(see Smith (2019))"), a full
stop inside it too when the bracket starts a sentence (D-447). A page bracket glued to a citation
("(2022)[p. 8]") goes with it.

A bracket of identifiers only, such as grant numbers ("(0801700)", "(grant no. DMS-1912345)"),
goes (#285, D-547). The other brackets are then judged on the text without them, as a second
run sees it: "Smith (527794) (2019)" reads "Smith"; an identifier beside citations in one
bracket goes with them, and a bracket left with only lead words ("(see (527794))") goes whole.

A text that cites two editions of a work ("Heydorn (1988/2019)", the edition signal) gives
a passage's pages in both: a bare round bracket of a page pair ("(153/150)") or of year-page
groups ("(1998, 195; 2019, 150)") is then a page reference, which goes like a citation; the
numbers step reads it where citations are read ("page 153, or 150"). A bare bracket of years
stays as printed. Without the signal a slash pair stays as printed, so fractions stay safe
(#650, D-812). With the signal a bracket made only of the parts of such citations goes whole
too: years, names with a year, and pages after "," or ":" ("Heydorn (1988/2019, 153/150)",
"(1998, 195–197; 2019, 150)", "(1998/2019; Smith 2001)"); where citations are read, its pages
are read as page references and its years stay as printed. A German page word reads a page
pair after it the same way ("S. 153/150" as "Seite 153 beziehungsweise 150", #1414).

A superscript number, list or range ("before.¹²", a raised "1,3" or "12–15") that names only
entries of the document's numbered reference list, matches no footnote and stands glued
where a footnote mark could stand goes too, in a document whose superscripts stand in three
places or more and name at least half of the list's entries, and whose running text cites
none of them as "[N]" (#100, Nature style; #1506; with the reference list kept, a "[N]" is
no such evidence, #1907); `footnotes.superscript_citations` finds
them, so that every inline step reads the text without them, as a second run does. Anything
else raised, an exponent or a mass number, is read as before.

Brackets are worked outermost first: a bracket that goes takes everything inside it along,
and inside one that stays, its inner brackets are looked at in turn. "et al." stays as
printed; reading it is #68's. Every reason names the citation as printed (D-175).
"""

from __future__ import annotations

import bisect
import itertools
import re
from collections.abc import Callable, Mapping, Sequence, Set
from dataclasses import dataclass, field
from functools import cache

from sci2audio.core import BlockKind, Document, Edit, EditKind, Span
from sci2audio.textprep.acronyms import find_definitions
from sci2audio.textprep.characters import (
    INVISIBLE,
    SOFT_HYPHEN,
    clear_of_soft_line_end,
    spaced_past_dropped,
)
from sci2audio.textprep.dated_names import names_a_place_or_event, names_no_author
from sci2audio.textprep.doubts import Doubt, Findings, Option, doubt_id
from sci2audio.textprep.links import (
    only_links_after,
    only_links_before,
    without_links,
)
from sci2audio.textprep.notation import (
    CITATION_ITEM,
    CITATION_NUMBER,
    PIECED_ARROW,
    Candidate,
    one_arrow_at_end,
)
from sci2audio.textprep.numbers_de import YEAR_WORDS
from sci2audio.textprep.readings import (
    BEFORE_CITATIONS,
    BlockView,
    Unread,
    ending_at,
    first_from,
    readings_of,
    second_run,
    through_clean_up,
    words_of,
)
from sci2audio.textprep.steps import Category, Stage, StepContext, TextStep
from sci2audio.textprep.utterances import ABBREVIATIONS
from sci2audio.textprep.wording import wording_for
from sci2audio.textprep.wordlists import abbreviations as abbreviation_list

# looks at a block's brackets beyond the first: one per bracket the text holds, since each
# look that changes something decides at least one more level of a nest (D-577, D-588)
_LOOK_BRACKETS = re.compile(r"[(\[]")
_MAX_BRACKET = 4000  # characters; a longer bracket is not a citation and is not parsed
_EDITS_LOOKED_BACK = 16  # inner edits read back before a bracket of years (D-599)
_HUNG = 24  # characters read back for a separator a removal leaves hanging (#372)
_LOOK_WORK = 8  # how many times its own length all looks at a block may read (D-599)
_NEST_NAMES = 256  # names a nest read by its parts may hold, so a level costs constant time
_NUMBER_BEFORE = re.compile(r"\d\s+\S+\Z")  # a word right after a number
_HANGING_MARK = re.compile(r"[:\-–—]")  # left hanging beside a citation part in a nest (#626)
# a round bracket of seasons, terms or months and a year: the letters alone do not say
# whether it cites a source or dates something (#1653)
_DOUBT = "citation-or-date"
# each such bracket is read once more to see what the other reading changes, so a block
# with more of them than this raises no doubt and costs no more than before
_BLOCK_DOUBTS = 8
_CITES, _DATES = "a", "b"
_DOUBT_OPTIONS = (
    Option(_CITES, "a citation of a source (author and year)"),
    Option(_DATES, "a date or period, read as printed"),
)
_DOUBT_QUESTION = (
    "Does this bracket cite a source (author and year), or does it give a date or period?"
)


@dataclass(frozen=True)
class CitationWords:
    """The words of one language that the citation rules use, lower case."""

    # words after which a numeric citation is part of the sentence; one with a space is a
    # phrase of printed words ("z. b.")
    before: frozenset[str]
    refs: frozenset[str]  # "Ref." and the like, replaced along with the citation
    ref_words: frozenset[str]  # "Reference [12]", replaced along only when capitalised
    nouns: frozenset[str]  # words after which a bracketed author-year citation is a noun
    asides: tuple[str, ...]  # phrases after which a citation is an aside after all
    lead: tuple[str, ...]  # words that may stand before citations inside brackets
    maths: frozenset[str]  # words after which square brackets are an interval, not citations
    numbered: frozenset[str]  # words after which square brackets hold a label's number
    particles: frozenset[str]  # lower-case parts of names
    months: frozenset[str]  # never the first word of an author
    articles: frozenset[str]  # before a name, a year bracket is no citation: "the Olympics (2016)"
    # patterns (regular expressions, matched in any case) for what a citation prints
    joins: str  # between two authors: "and", "&"
    others: str  # after the authors: "et al."
    other_words: frozenset[str]  # the words of `others`, never names: "et", "al."
    undated: str  # in place of a year: "in press", "n.d.", "forthcoming"
    dated: str  # what makes a bracket worth parsing besides a year: "in press", "n.d."
    page: str  # a page: "p. 8", "pp. 8–10"
    locators: str  # after the year: ", p. 8", ", Chapter 9", ", inter alia"
    same: str  # stands for the citation before it: "ibid." (#2857)
    emphasis: str  # a note on how a quotation is printed: "emphasis added" (#2857)
    abbreviations: frozenset[str] = frozenset()  # a full stop after these ends no sentence
    # words that may stand before an identifier in brackets: "(grant no. DMS-1912345)" (#285)
    funding: str = r"(?!)"
    and_word: str = "and"  # between two identifiers: "(0801700 and 527794)"
    or_word: str = "or"  # joins a list of numeric citation brackets as `and_word` does (#622)
    # more words that join a nest's items as `and_word` does, read as printed: "sowie" (#1429)
    nest_words: tuple[str, ...] = ()
    # more words that join as `or_word` does, each as printed and as read: "bzw.",
    # "beziehungsweise" (#1396 ruling, #2059); the word read joins as the printed one does, so
    # a second run that meets it reads the same
    or_words: tuple[tuple[str, str], ...] = ()
    # more words that join a run of citations as `and_word` does, read as printed: "sowie"
    # (#1396)
    run_words: tuple[str, ...] = ()
    # pair frames, each its first half (a word of `pair_words`) and its second: "sowohl [1] als
    # auch [3]" is a run whose join is read as printed, each bracket where it stands, but only
    # right after the first half, so "sowohl in A [1] als auch [3]" keeps its second item
    # (#1401)
    frames: tuple[tuple[str, str], ...] = ()
    # how the units step reads "%" after a number with a space, "" where it leaves it (#634)
    percent_said: str = ""
    # a page after a numeric citation's source, and how it is read: "[12, p. 3]" (#257)
    page_lead: str = r"pp?\.|pages?"
    page_words: tuple[str, str] = ("page", "pages")
    # a join word that reads twice when it stands before and after a removal (#628, #847):
    # every word that joins as "and" and "or" do, "&" and "nor" too, whichever side of the
    # citation a removed link stands on (#1248); in German "noch" as "nor" (#1286)
    join_words: str = r"and|or|nor|&"
    # German writes every noun with a capital: a capital word before a year bracket names an
    # author only after one of these words (or at a sentence start), not after an article or
    # an inflected adjective ("die neue Studie (2019)", "Die Olympischen Spiele (2016)")
    name_leads: frozenset[str] | None = None
    # a season, a term or a noun that stands before a year ("Sommer", "Wintersemester",
    # "Ausgabe"): alone with a plain year, as a bracket's only part, it dates something and
    # is no author ("(Sommer 2019)" stays; "(Sommer, 2019)", "(Sommer et al. 2019)", "(vgl.
    # Sommer 2019)" and "(Sommer 2019; Koch 2020)" still cite, #483). Several of them joined
    # by `and_word`, a slash or nothing date something too: "(Frühjahr und Sommer 2019)",
    # "(Herbst/Winter 2019)", "(Stand März 2020)", "(Spring and Summer 2019)" (#588, #595)
    periods: frozenset[str] = frozenset()
    # words that need two items: a run of citations after them is read even as an aside, as
    # a pair after them is (#624 ruling, #111); "either" for a run that "or" joins (#2015)
    pair_words: frozenset[str] = frozenset()
    # how the slash of an edition's pair is read: "page 153, or 150", "Seite 153
    # beziehungsweise 150", "1988, or 2019" (#650, D-812)
    edition_join: str = ", or"
    # citing verbs: a citation right after one is the verb's object, needed as after "in"
    # ("This extends [12]." reads "reference 12", "Using [2], we show this."), a closed list
    # so that a bracket after any other verb stays an aside ("Noise grows (Smith, 2019).",
    # #1426, #2623)
    verbs: frozenset[str] = frozenset()
    # forms that also stand with no object ("Species adapt [2]", "easy to use [2]") or as a
    # noun ("in use [2]"), accepted only as the clause's first words ("Consult [2]") or right
    # after one of `verb_subjects` that opens the clause, maybe after one of `clause_leads`
    # ("We use [2]", "and we follow [4]") (#2623)
    bare_verbs: frozenset[str] = frozenset()
    verb_subjects: frozenset[str] = frozenset()
    clause_leads: frozenset[str] = frozenset()
    # participles that also stand with no object ("Species are adapting [2]"), accepted only as
    # the clause's first word or after one of `participle_leads` ("by adapting [2]") (#2623)
    participles: frozenset[str] = frozenset()
    participle_leads: frozenset[str] = frozenset()
    # German V1 verbs that open a question or clause with nothing before them ("Zeigt [2],
    # dass es geht?"), where the citation right after is the subject (#2623)
    initial_verbs: frozenset[str] = frozenset()
    # German prints its participle and the verb of a dependent clause at the clause's end, in
    # the very forms of `verbs` ("wurde bestätigt (Müller, 2018)", "weil sie es erweitert
    # [12]"): a citation after such a form is an aside. A clause holding one of `auxiliaries`
    # makes the form a participle; one that a word of `dependent` opens, or that a relative
    # pronoun of `relatives` opens after a comma, maybe after a preposition, makes it final
    auxiliaries: frozenset[str] = frozenset()
    dependent: frozenset[str] = frozenset()
    relatives: frozenset[str] = frozenset()
    # words after which a lowercase "reference" or "references" right before a numeric
    # citation is the reading's own noun, so it is said once ("See references [1] or [3]",
    # #1282); not a join or a preposition of a fixed phrase, after which it is a word of the
    # sentence and the citation an aside ("sense and reference [52]", "frame of reference
    # [12]", "call by reference [3]", "used as reference [5]"). German capitalises every
    # noun: its words are `ref_words`
    noun_leads: frozenset[str] = frozenset()
    # prepositions whose own object can be told after a citation, each with the word that
    # ends its first part ("between 5 and 7", "from 5 to 7"): a citation between one and its
    # object is an aside (#1306). For one that is also of `pair_words` ("between") the object
    # may be a noun phrase alone ("between the two layers"), and one bracket of two whole
    # numbers after it is an interval ("between [1, 3]")
    spans: tuple[tuple[str, str], ...] = ()
    # words that open a noun phrase, so that the object follows: "between [3] the two layers"
    determiners: frozenset[str] = frozenset()
    # words of `before` that are a whole clause with their citation, not a phrase that only
    # opens one: "See [1]; [2] shows more" (#2581)
    imperatives: frozenset[str] = frozenset()
    # a word that opens a phrase no clause ends, whatever words follow it up to a citation: "As
    # shown in [1]; [2] we see", "According to [1]; [2] we see" (a pattern, #2581)
    phrase_openers: str = r"(?!)"
    # a short pointer that makes a citation after it needed as its long form in `before` and
    # `nouns` does: "s. [3]", "s. a. (Müller, 2019)", not the seconds of "5 s. [3]" (a pattern,
    # #2649)
    short_pointers: str = r"(?!)"
    # the nouns that name more than one source before a bracket: "Refs. [1]; [2] show" (#2581)
    plural_refs: frozenset[str] = frozenset()
    # words that open a clause with a comma after them, so that a citation next is its subject:
    # "however, [2] disagrees" (a pattern, #2580)
    comma_words: str = r"(?!)"
    # ... unless one of these follows it, which can be no verb: "however, [2] we see" (#2580)
    no_verbs: frozenset[str] = frozenset()
    # what opens a phrase that a comma ends before the sentence's subject: "In 2019, [2] showed",
    # "Based on this, [2] uses" (a pattern, #2591). German has no conjunction and no "um" here:
    # after a clause of theirs the main clause starts with its verb, so a citation after the
    # comma is an aside ("Wenn es wächst, [2] sinkt die Güte")
    openings: str = r"(?!)"
    # a word of `before` that sets its sources against the subject, so that a comma after them
    # ends the phrase: "Unlike [1], [2] uses noise" (#2591)
    contrasts: frozenset[str] = frozenset()
    # conjunctions that open a clause, so that a citation right after one is its subject: "While
    # [1] uses noise" (a pattern, #2597); not "that" as a pronoun: "similar to that [3] used"
    conjunctions: str = r"(?!)"
    # ... and those that also join words, so only after a comma or where a clause starts: "ice,
    # but [2] shows" (a pattern, #2597)
    clause_joins: str = r"(?!)"
    # German ends the clause of `conjunctions` with its verb, so any word may follow the subject
    # ("weil [1] Rauschen nutzt") but one of these, which is a subject itself or a genitive after
    # the preposition "während"; empty where the verb follows the subject, as in English (#2597)
    own_subjects: frozenset[str] = frozenset()


# a chapter's or a section's number: "2.1", "II", "II-D" (#2892)
_PART = r"(?:\d+(?:\.\d+)*|[ivx]+(?![^\W\d_]))(?:-[a-z](?![^\W_]))?"
# a page: digits, or Roman numerals of the front matter ("S. XV", "pp. iv–vi", #455); no "d" or
# "m", so a name after "S." ("S. Mill") is never a page. A citation's pattern ignores case
_PAGE = r"(?:\d+|(?=[ivxlc])c{0,3}(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})(?![^\W\d_]))"

# a page after a citation's year with no "p." or "S." before it, as Chicago and most German
# humanities papers print it: "(Smith 2019, 45)", "4–7", "108f.", "113 ff." (#2846). A year
# alone is another year of the citation, and a number with a word or a sign after it is no page:
# "(Smith 2019, 12 participants)", "(Brandt, 2018, 95%)"
_BARE_PAGE = (
    r"(?!(?:1[5-9]\d\d|20\d\d)(?!\d|\s*[-–—]\s*\d))[1-9]\d{0,3}(?:\s*[-–—]\s*[1-9]\d{0,3})?"
    r"(?:\s?ff?\b\.?)?(?=\s*(?:[,;)\]]|\.?\s*\Z|(?:and|und|u\.|&)\s*[1-9]))"
)

# ... and a page of the front matter, small Roman numerals of two letters or more: ", xxi"
_BARE_ROMAN = r"(?-i:(?=[ivxlc]{2})c{0,3}(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})(?![^\W\d_]))"

# a page of a book cited by its first and second edition: "A 51", "A 51/B 75" (Kant, #2857)
_AB_PAGE = r"[ab]\s?\d+(?:\s*[-–—]\s*\d+|\s?ff?\b\.?)?"
_EDITION_PAGES = rf"{_AB_PAGE}(?:\s*/\s*{_AB_PAGE})?(?!\w)"

# "in Vorbereitung" abbreviated, only before what may follow a year in a citation (the bracket's
# end, ";" or ","), since "Vorb." also shortens "Vorbemerkung": "(in Vorb. 3)" is no year (#2150)
_IN_VORB = r"in\s+Vorb\.(?=\s*(?:[);,\]]|\Z))"

# fmt: off
WORDS: dict[str, CitationWords] = {
    "en": CitationWords(
        before=frozenset((
            "in", "by", "of", "from", "to", "see", "also", "and", "or", "with", "following",
            "than", "like", "unlike", "on", "under", "via", "cf.", "e.g.", "e.g.,", "i.e.",
            "i.e.,", "per", "within", "into", "about", "against",
            "between",  # its citations are its object, never an aside (#1298)
            "as",  # "as [12] shows", as German "wie" (#1396)
        )),
        refs=frozenset(["ref.", "refs."]),
        ref_words=frozenset(["Reference", "References"]),
        nouns=frozenset((
            "in", "by", "of", "from", "to", "see", "with", "following", "than", "like", "unlike",
            "on", "under", "via", "cf.", "as", "per", "within", "into", "about", "against",
        )),
        asides=("so on", "and so forth"),
        lead=(
            "for a review, see",
            "for a review see",
            "for example,",
            "for example",
            "see also",
            "see, e.g.,",
            "see e.g.,",
            "see e.g.",
            "but see",
            "compare",
            "see",
            "cf.",
            "e.g.,",
            "e.g.",
            "i.e.,",
            "i.e.",
        ),
        maths=frozenset((
            "ci", "cis", "interval", "intervals", "range", "ranges",
            "iqr", "iqrs", "cri", "cris", "hdi", "hdis", "hpdi", "hpdis",
            "hpd", "hpds", "bci", "bcis", "eti", "etis", "sd", "sds",
        )),
        numbered=frozenset((
            "eq.", "eqs.", "equation", "equations", "fig.", "figs.", "figure", "figures",
            "tab.", "table", "tables", "sec.", "section", "sections", "step", "steps", "line",
            "lines", "algorithm", "chapter", "appendix", "theorem", "lemma",
        )),
        particles=frozenset((
            "van", "von", "de", "der", "den", "del", "della", "di", "da", "du", "la", "le", "ten",
            "ter", "dos", "das",
        )),
        months=frozenset((
            "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "sept", "oct", "nov",
            "dec", "january", "february", "march", "april", "june", "july", "august", "september",
            "october", "november", "december",
        )),
        articles=frozenset(["the", "a", "an"]),
        periods=frozenset((
            "summer", "spring", "fall", "autumn", "winter", "semester", "term", "quarter",
            # what is built, opened or released: "(Built 1998)" (#3080); no word that is a
            # surname too, as "Born" and "Bond"
            "built", "rebuilt", "renovated", "restored", "refurbished", "completed", "opened",
            "reopened", "closed", "demolished", "founded", "established", "incorporated",
            "launched", "released", "published", "revised", "updated", "amended", "adopted",
            "ratified", "elected", "retired", "vintage", "model", "premiere", "edition",
        )),
        pair_words=frozenset(["between", "both", "either"]),
        spans=(("between", "and"), ("from", "to")),
        determiners=frozenset((
            "the", "a", "an", "this", "that", "these", "those", "its", "their", "our", "his",
            "her", "two", "three", "both", "each", "all",
        )),
        imperatives=frozenset(["see", "cf."]),
        phrase_openers=r"as|according",
        plural_refs=frozenset(["refs.", "references"]),
        comma_words=(
            r"(?:(?:more|most)\s+)?[a-z]+ly|however|moreover|furthermore|further|also|besides|"
            r"in\s+addition|(?:in|by)\s+(?:contrast|comparison)|on\s+the\s+(?:contrary|other\s+hand|"
            r"one\s+hand)|instead|rather|otherwise|nevertheless|nonetheless|even\s+so|still|yet|"
            r"likewise|thus|hence|therefore|as\s+a\s+(?:result|consequence)|to\s+this\s+end|indeed|"
            r"in\s+(?:fact|particular|general|turn|short|summary)|of\s+course|overall|for\s+"
            r"(?:example|instance)|first|second|third|next|then|later|afterwards|meanwhile|"
            r"at\s+the\s+same\s+time|here|again"
        ),
        no_verbs=frozenset((
            "i", "we", "you", "he", "she", "it", "they", "one", "there", "who", "which", "what",
            "a", "an", "the", "this", "that", "these", "those", "its", "their", "our", "his",
            "her", "some", "any", "every", "no", "and", "or", "nor", "but", "if", "when", "while",
            "because", "since", "where", "whereas", "although", "though", "whether", "than", "in",
            "on", "at", "by", "for", "of", "from", "to", "with", "without", "within", "into",
            "about", "against", "among", "between", "through", "during", "before", "after",
            "over", "under", "as", "per", "via", "unlike", "many", "several", "few", "various",
            "such", "another", "other", "two", "three", "four", "five", "here",
        )),
        openings=(
            r"about|above|according|across|after|along(?:side)?|although|amid|among|apart|around|"
            r"as|aside|at|because|before|behind|below|beyond|building|by|compared|concerning|"
            r"contrary|despite|due|during|even|except|following|for|from|given|if|in|inside|"
            r"instead|like|near|on|once|outside|over|per|rather|regarding|relative|similar|since|"
            r"though|through|throughout|to|together|under|unlike|until|upon|using|via|when|"
            r"whenever|where|whereas|while|with|within|without|"
            r"[a-z]+(?:ed|ing)\s+(?:by|from|on|to|upon|with)|"
            r"(?:[\w-]+\s+){1,3}(?:later|earlier|ago)|last\s+year"
        ),
        contrasts=frozenset(["unlike"]),
        conjunctions=(
            r"(?<!\b(?:to|of|by|on|as)\s)(?<!\bfor\s)(?<!\b(?:with|than|from|like)\s)that|"
            r"(?<!\ba\s)while|because|whereas|if|whether|although|though|since|when|where|unless"
        ),
        clause_joins=r"and|but",
        verbs=frozenset((
            "extends", "generalises", "generalizes", "confirms", "contradicts", "refutes",
            "reproduces", "replicates", "revisits", "cites", "adopts", "employs", "compares",
            "combines", "outperform", "outperforms", "surpass", "surpasses", "consults",
            "implements", "modifies", "refines", "evaluates", "using",
        )),
        bare_verbs=frozenset((
            "use", "follow", "extend", "generalise", "generalize", "confirm", "contradict",
            "refute", "reproduce", "replicate", "revisit", "cite", "adopt", "adapt", "apply",
            "employ", "compare", "combine", "consult", "implement", "modify", "simplify",
            "refine", "evaluate",
        )),
        verb_subjects=frozenset(("we", "they", "i", "you", "to")),
        clause_leads=frozenset((
            "that", "if", "when", "while", "because", "since", "although", "though", "and",
            "but", "or", "here", "now", "then", "thus", "hence", "therefore",
        )),
        participles=frozenset((
            "extending", "generalising", "generalizing", "confirming", "contradicting",
            "refuting", "reproducing", "replicating", "revisiting", "citing", "adopting",
            "adapting", "applying", "employing", "comparing", "combining", "outperforming",
            "surpassing", "consulting", "implementing", "modifying", "simplifying", "refining",
            "evaluating", "benchmarking",
        )),
        participle_leads=frozenset(("by", "when", "while", "after", "before", "without")),
        noun_leads=frozenset((
            "in", "see", "also", "cf.", "e.g.", "e.g.,", "i.e.", "i.e.,", "from", "to", "than",
            "like", "unlike", "on", "via", "per", "into", "about", "against",
        )),
        joins=r"and|&",
        others=r"et\s+al\.",
        other_words=frozenset(["et", "al."]),
        # "in prep." and "in preparation" stand in for a year as "in press" does (#1284)
        undated=r"in\s+press|in\s+prep(?:\.|aration)|n\.\s?d\.|forthcoming",
        dated=r"in\s+press|in\s+prep(?:\.|aration)|n\.\s?d\.",
        page=r"pp?\.\s*\d+(?:\s*[-–—]\s*\d+)?",
        locators=(
            rf"pp?\.\s*{_PAGE}(?:\s*[-–—]\s*{_PAGE})?|chapters?\s+{_PART}|"
            rf"ch(?:ap)?\.\s*{_PART}|sec(?:tions?|s?\.)\s*{_PART}|§+\s*{_PART}|inter\s+alia|"
            r"parts?\s+(?:\d+|[ivx]+)\b|(?:fn|nn?)\.\s*\d+|vol(?:ume|\.)\s*(?:\d+|[ivx]+)\b|"
            rf"(?:fig(?:ures?|s?\.)|tab(?:les?|\.))\s*\d+[a-z]?\b|{_EDITION_PAGES}"
        ),
        same=r"ibid(?:em\b|\.)",
        emphasis=(
            r"(?:my|our|original|author[’']s)\s+(?:emphas[ie]s|italics)|"
            r"(?:emphas[ie]s|italics)\s+(?:added|mine|ours|in\s+(?:the\s+)?original)"
        ),
        funding=(
            r"(?:grant\s+agreement|grants?|awards?|contracts?|projects?)(?:\s+(?:nos?\.|numbers?))?"
            r"|nos?\."
        ),
    ),
    "de": CitationWords(
        before=frozenset((
            "in", "bei", "von", "vom", "aus", "nach", "gemäß", "laut", "siehe", "auch", "und",
            "oder", "mit", "wie", "als", "durch", "auf", "über", "unter", "vgl.", "zu", "zur",
            "zum", "im", "beim", "seit", "gegenüber", "etwa", "bzw.", "sowie",
            "zwischen",  # (#1298)
            "beziehungsweise", "bzw",  # the other forms of "bzw." (#2147)
            "z. b.", "z. b.,", "z.b.", "z.b.,", "bspw.", "bspw.,",  # as "e.g." (#1396)
        )),
        short_pointers=r"(?<![\w.%°/·-])(?<!\d\s)s\.(?:\s?a\.)?",
        refs=frozenset(["ref.", "refs.", "lit."]),
        ref_words=frozenset(["Quelle", "Quellen", "Referenz", "Referenzen", "Literatur"]),
        nouns=frozenset((
            "in", "bei", "von", "vom", "aus", "nach", "gemäß", "laut", "siehe", "mit", "wie",
            "als", "durch", "auf", "über", "unter", "vgl.", "zu", "zur", "zum", "im", "beim",
            "seit", "gegenüber",
        )),
        asides=("und so weiter", "usw.", "etc."),
        lead=(
            "für einen überblick siehe",
            "für einen überblick vgl.",
            "zum beispiel",
            "siehe auch",
            "s. auch",
            "s. a.",
            "s.a.",
            "siehe z. b.",
            "siehe z.b.",
            "siehe etwa",
            "aber siehe",
            "siehe",
            "vgl. auch",
            "vgl. z. b.",
            "vgl. z.b.",
            "vgl. etwa",
            "vgl. dazu",
            "vgl.",
            "z. b.",
            "z.b.",
            "u. a.",
            "u.a.",
            "etwa",
            "s.",
        ),
        maths=frozenset((
            "ki", "kis", "ci", "cis", "intervall", "intervalle", "konfidenzintervall",
            "konfidenzintervalle", "vertrauensintervall", "vertrauensintervalle",
            "kredibilitätsintervall", "kredibilitätsintervalle", "glaubwürdigkeitsintervall",
            "glaubwürdigkeitsintervalle", "prädiktionsintervall", "prädiktionsintervalle",
            "vorhersageintervall", "vorhersageintervalle", "toleranzintervall",
            "toleranzintervalle", "unsicherheitsintervall", "unsicherheitsintervalle",
            "bereich", "bereiche", "wertebereich", "wertebereiche", "streubereich",
            "streubereiche", "schwankungsbereich", "schwankungsbereiche", "vertrauensbereich",
            "vertrauensbereiche", "interquartilsbereich", "interquartilbereich",
            "spanne", "spannen", "spannweite", "spannweiten", "streuungsbreite",
            "variationsbreite", "iqa", "iqas", "iqb", "iqr", "iqrs",
            "interquartilsabstand", "interquartilabstand", "quartilsabstand",
            "cri", "cris", "hdi", "hdis", "hpdi", "hpdis", "hpd", "hpds",
            "bci", "bcis", "eti", "etis", "sd", "sds",
        )),
        numbered=frozenset((
            "gl.", "gleichung", "gleichungen", "abb.", "abbildung", "abbildungen", "tab.",
            "tabelle", "tabellen", "abschn.", "abschnitt", "abschnitte", "kap.", "kapitel",
            "schritt", "schritte", "zeile", "zeilen", "algorithmus", "anhang", "satz", "lemma",
            "fig.", "eq.", "sec.",
        )),
        particles=frozenset((
            "van", "von", "de", "der", "den", "del", "della", "di", "da", "du", "la", "le", "ten",
            "ter", "dos", "das", "zu", "zur", "vom",
        )),
        months=frozenset((
            "jan", "feb", "mär", "märz", "apr", "mai", "jun", "juni", "jul", "juli", "aug", "sep",
            "sept", "okt", "nov", "dez", "januar", "jänner", "februar", "april", "august",
            "september", "oktober", "november", "dezember",
        )),
        articles=frozenset((
            "der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "einer",
            "eines", "im", "am", "zum", "zur", "vom", "beim", "ins", "ans",
        )),
        joins=r"und|u\.|&",
        others=r"et\s+al\.|u\.\s?a\.",
        other_words=frozenset(["et", "al.", "u.", "a.", "u.a."]),
        # an English work's stand-ins in a German text as in an English one (#1284); "in Vorb."
        # only where a year could stand, so "(in Vorb. 3)" is none (#2150). The spelled-out
        # "in Vorbereitung" is not in `dated`: German capitalises nouns, so "(Novelle in
        # Vorbereitung)" would look like an author's
        undated=(
            r"im\s+Druck|in\s+press|in\s+prep(?:\.|aration)|o\.\s?J\.|n\.\s?d\.|"
            rf"in\s+Vorbereitung|{_IN_VORB}|forthcoming"
        ),
        dated=rf"im\s+Druck|in\s+press|in\s+prep(?:\.|aration)|o\.\s?J\.|n\.\s?d\.|{_IN_VORB}",
        page=r"(?:S|pp?)\.\s*\d+(?:\s*[-–—]\s*\d+)?(?:\s*ff?\.)?",
        locators=(
            rf"(?:S|pp?)\.\s*{_PAGE}(?:\s*[-–—]\s*{_PAGE})?(?:\s*ff?\.)?|"
            rf"Kap(?:itel|\.)\s*{_PART}|Abschn(?:itt|\.)\s*{_PART}|"
            r"§+\s*\d+(?:\.\d+)*|Rn\.\s*\d+(?:\s*[-–—]\s*\d+)?|"
            r"Teil\s+(?:\d+|[ivx]+)\b|(?:Fn|Anm)\.\s*\d+|(?:Bd\.|Band)\s*(?:\d+|[ivx]+)\b|"
            rf"(?:Abb(?:ildung|\.)|Tab(?:elle|\.))\s*\d+[a-z]?\b|{_EDITION_PAGES}"
        ),
        # and in the words a first run reads them with
        same=r"ebd\.|ebenda\b|a\.\s?a\.\s?O\.|am\s+angegebenen\s+Ort\b",
        emphasis=(
            r"(?:eigene\s+)?(?:Herv(?:orh)?\.|Hervorhebung(?:en)?)(?:\s+(?:i\.\s?(?:O|Orig)\.|"
            r"im\s+Original|d\.\s?(?:Verf|Autors?|A|V)\b\.?|durch\s+(?:den|die)\s+\w+|"
            r"von\s+mir|hinzugefügt|[A-Z]\.\s?[A-Z]\.))?"
        ),
        funding=(
            r"(?:Förderkennzeichen|Fördernummer|FKZ|Projekt(?:nummer|nr\.)?|Grant)(?:\s+Nr\.)?"
            r"|Nr\."
        ),
        and_word="und",
        or_word="oder",
        nest_words=("sowie",),
        or_words=(
            ("bzw.", "beziehungsweise"),
            ("beziehungsweise", "beziehungsweise"),
            ("bzw", "bzw"),  # as printed, as the abbreviations step leaves it (#2147)
        ),
        run_words=("sowie",),
        frames=(("sowohl", "als auch"),),
        percent_said="Prozent",
        join_words=r"und|oder|sowie|bzw\.|bzw|noch|&",
        page_lead=r"S\.|Seiten?|pp?\.",
        page_words=("Seite", "Seiten"),
        edition_join=" beziehungsweise",
        name_leads=frozenset((
            "wie", "siehe", "gegen", "unter", "über", "oder", "aber", "sowie", "haben", "zeigen",
            "zeigten", "fanden", "finden", "schreiben", "beschreiben", "argumentieren", "betonen",
            "nennen", "kamen", "kommen", "folgen", "folgend", "nachdem", "seit", "bereits",
        )),
        periods=YEAR_WORDS | frozenset((
            "ausgabe", "auflage", "stand", "fassung", "version", "jahrgang", "semester", "quartal",
            "saison", "spielzeit", "welle", "erhebung", "erhebungswelle", "zensus", "mikrozensus",
            "haushaltsjahr", "geschäftsjahr", "berichtsjahr", "kalenderjahr", "schuljahr",
            "studienjahr",
            # what is built, opened or released: "(Baujahr 2010)" (#3080); no word that is a
            # surname too, as "Wahl" and "Weihe"
            "baujahr", "modelljahr", "erstzulassung", "neubau", "umbau", "anbau", "wiederaufbau",
            "ausbau", "abriss", "fertigstellung", "inbetriebnahme", "stilllegung", "einweihung",
            "eröffnung", "wiedereröffnung", "schließung", "sanierung", "renovierung",
            "modernisierung", "restaurierung", "erweiterung", "gründung", "gründungsjahr",
            "auflösung", "übernahme", "einführung", "markteinführung", "erscheinungsjahr",
            "erstausgabe", "neuauflage", "veröffentlichung", "erstveröffentlichung", "kinostart",
            "erstausstrahlung", "uraufführung", "premiere", "verfilmung", "erstflug",
            "stapellauf", "abitur", "promotion", "habilitation", "staatsexamen", "approbation",
            "amtsantritt", "beitritt", "geburtsjahr", "todesjahr", "erstbeschreibung",
            "erstbesteigung", "novellierung", "inkrafttreten",
        )),
        pair_words=frozenset(["zwischen", "beide", "beiden", "sowohl", "entweder"]),
        spans=(("zwischen", "und"), ("von", "bis")),
        determiners=frozenset((
            "der", "die", "das", "den", "dem", "des", "ein", "eine", "einem", "einen", "einer",
            "eines", "dieser", "diese", "dieses", "diesem", "diesen", "ihren", "ihrem", "ihrer",
            "seinen", "seinem", "seiner", "zwei", "drei", "beiden", "allen",
        )),
        imperatives=frozenset(["siehe", "vgl."]),
        phrase_openers=r"wie|entsprechend",
        plural_refs=frozenset(["refs.", "quellen", "referenzen"]),
        comma_words=(
            r"jedoch|dagegen|hingegen|allerdings|im\s+gegen(?:satz\s+dazu|teil)|andererseits|"
            r"einerseits|demgegenüber|außerdem|zudem|ferner|weiterhin|darüber\s+hinaus|überdies|"
            r"ebenso|ebenfalls|trotzdem|dennoch|gleichwohl|nichtsdestotrotz|nichtsdestoweniger|"
            r"stattdessen|vielmehr|somit|daher|deshalb|folglich|demnach|tatsächlich|insbesondere|"
            r"zum\s+beispiel|beispielsweise|zunächst|schließlich|erstens|zweitens|drittens|"
            r"kürzlich|später|gleichzeitig|insgesamt"
        ),
        no_verbs=frozenset((
            "ich", "wir", "du", "er", "sie", "es", "ihr", "man", "der", "die", "das", "den",
            "dem", "des", "ein", "eine", "einen", "einem", "einer", "eines", "dieser", "diese",
            "dieses", "diesem", "diesen", "kein", "keine", "und", "oder", "bzw", "sowie", "aber",
            "sondern",
            "wenn", "weil", "da", "dass", "ob", "obwohl", "während", "wo", "wie", "als", "in",
            "im", "an", "am", "auf", "aus", "bei", "beim", "von", "vom", "zu", "zum", "zur",
            "nach", "mit", "ohne", "für", "gegen", "um", "durch", "über", "unter", "vor",
            "zwischen", "seit", "laut", "gemäß", "viele", "mehrere", "einige", "wenige", "andere",
            "solche", "zwei", "drei", "vier", "fünf", "hier",
        )),
        openings=(
            r"am|an|anders\s+als|anhand|auf|aufgrund|aus|ausgehend|außerhalb|basierend|bei|beim|"
            r"durch|entgegen|entsprechend|für|gegen|gegenüber|gemäß|im|in|innerhalb|laut|mit|nach|"
            r"neben|trotz|über|unter|verglichen|vom|von|vor|wegen|zu|zum|zur|zwischen"
        ),
        conjunctions=r"dass|daß|weil|während|wohingegen|ob|obwohl|da|wenn|wo",
        clause_joins=r"und|aber|denn",
        own_subjects=frozenset((
            "ich", "wir", "du", "er", "man", "der", "des", "dieser", "dieses", "jeder", "eines",
        )),
        verbs=frozenset((
            "erweitert", "erweitern", "bestätigt", "bestätigen", "widerlegt", "widerlegen",
            "zitiert", "zitieren", "verallgemeinert", "verallgemeinern",
            "nutzt", "nutzen", "nutzend", "verwendet", "verwenden",
            "verwendend", "übertrifft", "übertreffen", "vergleicht", "vergleichen",
            "kombiniert", "kombinieren", "adaptiert", "adaptieren", "übernimmt", "übernehmen",
            "reproduziert", "reproduzieren", "repliziert", "replizieren",
        )),
        bare_verbs=frozenset(["folgen"]),
        verb_subjects=frozenset(["wir"]),
        clause_leads=frozenset(("und", "aber", "denn", "oder")),
        initial_verbs=frozenset((
            "zeigt", "zeigen", "zeigte", "zeigten", "belegt", "belegen", "beweist", "beweisen",
            "erklärt", "erklären", "findet", "finden", "fand", "fanden", "berichtet", "berichten",
            "untersucht", "untersuchen", "prüft", "prüfen", "stützt", "stützen", "gilt", "gelten",
            "folgt", "folgen", "liefert", "liefern", "misst", "messen", "löst", "lösen",
            "bietet", "bieten", "nennt", "nennen", "beschreibt", "beschreiben", "weist", "weisen",
        )),
        auxiliaries=frozenset((
            "wird", "werden", "wurde", "wurden", "worden", "würde", "würden", "werde", "ist",
            "sind", "war", "waren", "sei", "seien", "wäre", "wären", "gewesen", "hat", "haben",
            "hatte", "hatten", "habe", "hätte", "hätten",
            # in reported speech: "man müsse dies nutzen [2]" (#2846)
            "könne", "müsse", "solle", "dürfe", "wolle", "möge",
            "kann", "können", "konnte", "konnten", "könnte", "könnten", "muss", "müssen",
            "musste", "mussten", "müsste", "müssten", "soll", "sollen", "sollte", "sollten",
            "will", "wollen", "wollte", "wollten", "darf", "dürfen", "durfte", "durften",
            "dürfte", "dürften", "mag", "mögen", "möchte", "möchten", "lässt", "lassen", "ließ",
            "ließen",
        )),
        dependent=frozenset((
            "dass", "daß", "weil", "da", "wenn", "ob", "obwohl", "obgleich", "als", "nachdem",
            "indem", "sodass", "damit", "während", "bevor", "falls", "sofern", "soweit", "wie",
            "wo", "was", "wer", "womit", "wodurch", "wobei", "worin", "wofür", "weshalb",
            "warum", "seitdem", "ehe",
        )),
        relatives=frozenset((
            "der", "die", "das", "dem", "den", "deren", "dessen", "denen", "welche", "welcher",
            "welches", "welchem", "welchen",
        )),
        abbreviations=frozenset((
            "a.", "abb.", "abschn.", "al.", "aufl.", "b.", "bd.", "bspw.", "bzw.", "ca.", "d.",
            "d.h.", "dr.", "etc.", "evtl.", "f.", "ff.", "ggf.", "gl.", "h.", "hrsg.", "inkl.",
            "insb.", "j.", "jh.", "kap.", "nr.", "o.", "o.j.", "prof.", "s.", "sog.", "tab.",
            "u.", "u.a.", "usw.", "vgl.", "vs.", "z.", "z.b.",
        )),
    ),
}
# fmt: on

_NUMBER = CITATION_NUMBER
_ITEM = CITATION_ITEM
# the year of a law report, part of the case's name: "[1999] 2 AC 1", "[2015] EWCA Civ 12" (#2791)
# words that say what the number in the bracket after them is, so it is no grant number: "The code
# (A12345)", "Die Rufnummer (0301234567)"; and what is pressed or chosen: "Press [1]" (#2806)
_NAMES_ITS_NUMBER = {
    "en": re.compile(
        r"(?i:\b(?:codes?|flights?|zip|postcodes?|phone|telephone|fax|models?|passwords?|barcodes?"
        r"|(?:phone|telephone|fax|serial|part|account|order|case|file|model|flight|room|item)"
        r"\s+numbers?))\s*\Z"
    ),
    "de": re.compile(
        r"(?:(?i:\b\w*codes?)|\b(?:Rufnummer|Telefonnummer|Faxnummer|Handynummer|Seriennummer"
        r"|Artikelnummer|Bestellnummer|Kontonummer|Modellnummer|Flugnummer|Hausnummer|Postleitzahl"
        r"|PLZ|Aktenzeichen|Fl[uü]ge?|Modelle?|Telefon|Tel\.|Fax|Passwort|Kennwort))\s*\Z"
    ),
}
_CHOSEN = {
    "en": re.compile(r"(?i:\b(?:press|button|key|option))\s*\Z"),
    "de": re.compile(r"\b(?:[Dd]rücken\s+Sie|[Dd]rücke|Taste|Option)\s*\Z"),
}
# a matrix of whole numbers after its word, "[[1, 2], [3, 4]]", and the words before a vector or
# a scale in square brackets (#2808)
_MATRIX_ROW = r"\[\s*-?\d{1,4}(?:\s*,\s*-?\d{1,4}){1,11}\s*\]"
_MATRIX = re.compile(rf"\[\s*{_MATRIX_ROW}(?:\s*,\s*{_MATRIX_ROW}){{1,11}}\s*\]")
_NAMES_A_MATRIX = re.compile(
    r"(?i:\b(?:matrix|matrices|arrays?|lists?|tensors?|grids?|matrizen|listen?|tensoren|gitter))"
    r"\s*\Z"
)
_NAMES_A_VECTOR = re.compile(
    r"(?i:\b(?:vectors?|arrays?|lists?|tuples?|vektor(?:en|s)?|listen?|tupel))\s*\Z"
)
_NAMES_A_SCALE = re.compile(r"\b(?:[Ss]cale\s+of|Skala\s+von)\s*\Z")
_NUMBER_LIST = re.compile(r"\s*\d{1,4}(?:\s*,\s*\d{1,4}){1,31}\s*")
_YEAR_THEN_WORD = re.compile(r"\[(?:1[5-9]|20)\d\d\]\s+[^\W\d_]{2}")
_LAW_REPORT = re.compile(
    r"\[(?:1[5-9]|20)\d\d\]\s(?:\d{1,2}\s)?"
    r"(?:[A-Z]{2,6}(?:\s(?:Civ|Crim|Admin|Ch|Fam|QB|KB|TCC|Comm|Pat))?|(?:[A-Z]\.\s?){2,4}"
    r"|All\sE\.?R\.?|Ch|Fam|Lloyd['\u2019]s\sRep\.?)\s\d{1,5}(?![\w%]|[.,]\d)"
)
_NUMERIC = re.compile(rf"\s*{_ITEM}(?:\s*[,;]\s*{_ITEM})*\s*\Z")
# an item a reading names: a number, a range, or a chain of ranges that a dash range of
# brackets makes ("[1]–[3]–[5]" holds "1–3–5", #1280)
_ITEMS = re.compile(rf"{_NUMBER}(?:\s*[-–—]\s*{_NUMBER})*")
_ITEM_DASH = re.compile(r"\s*[-–—]\s*")
# alphanumeric keys (alpha style "[Knu84]", "[GKL+19]"; LNI "[MH17]", "[Fa14]"; #254, D-646): a
# capital, one to three more letters, maybe "+", two digits, maybe a letter. Two letters at
# least, so "[C60]" and "[CO2]" are never keys; no ranges and no mix with numbers
_KEY = r"[A-Z][A-Za-z]{1,3}\+?\d{2}[a-z]?(?![\w+])"
_KEYS = re.compile(rf"\s*{_KEY}(?:\s*[,;]\s*{_KEY})*\s*\Z")
_KEY_ITEMS = re.compile(_KEY)
# shaped like keys, but they name a thing (particulate matter, an ion, a product); a bracket
# holding one stays as printed (D-646)
KEY_LOOK_ALIKES = frozenset(("PM10", "PM25", "SO42", "Win10", "Win11", "COVID19"))
# "↔" too: the numbers step reads "←−→" as it, and "x ←−→ [2]" keeps its bracket (#593);
# "≠" is a sign as "=" is (#1429)
# "=>" and "<=>" are the arrows "⇒" and "⇔", after which a citation goes; their ">" compares
# nothing (#2859)
_ASCII_ARROW_END = re.compile(r"(?<![<>=⇐\u0338])<?=>\Z")
_MATHS_SIGNS = "=≠∈∉→←↔↦<>≤≥×±∼≈⊂⊆∪∩"
_YEAR = r"(?:1[5-9]\d\d|20\d\d)(?:[a-z](?:\s*,\s*[a-z](?![a-z]))*)?(?![\w])"
_LETTER = r"(?:[^\W\d_]|[̀-ͯ])"
_WORD = rf"{_LETTER}+(?:(?:[’'-]|-\n){_LETTER}+)*"
_SPACE = re.compile(r"\s+")
_FIVE_DIGITS = re.compile(r"\d{5}")  # every identifier holds a run of five digits (#313)
_PUNCTUATION_ONLY = re.compile(r"[\s,;:.]+")  # between and after lead words
_SEPARATORS_ONLY = re.compile(r"[\s,;]+")  # what two removals may both take along (#1508)
_DECIMAL_COMMA = re.compile(r"\d,\d")
_SQUARE = re.compile(r"\[([^\[\]]*)\]")  # what a square bracket holds
_UNREAD = re.compile(r"[\s.,;:!?]*")  # what a removal may leave to a link's
_PRIME_BEFORE_A_NAME = re.compile(r"[\u2032\u2033\u00b4'](?=[^\W\d_])")
_NUMBER_GLUED_AFTER = re.compile(r"[.,]?\d")  # a number glued to a bracket's end
# a round bracket right after a word holding only a short form as the acronyms step defines
# one ("(MLP)", "(RNNGs)", "(LeGo-BiO)"), never a one-letter function call "f(XY)" (#2065);
# or after an abbreviation, which a second run sees as a word ("Refs.(RNN)[1]", #2801)
_SHORT_FORM_BRACKET = re.compile(
    r"(?:[^\W\d_][ \u00a0\n]|[^\W\d_]{2,}|[^\W\d_]\.[ \u00a0\n]?)"
    r"\(([^\W\d_]{2,11}|[^\W\d_]+[-\u2010][^\W\d_]+)\)\Z"
)
# between "[1]" and "[3]" of a range; PDF text often carries a figure dash, a minus sign or a
# Unicode hyphen there, which the units and numbers steps read as dashes too (#1254)
_RANGE_GAP = re.compile(r"\s*[\u2010-\u2014\u2212-]\s*")
_BARE_GAP = re.compile(r"\s*")
_LIST_SEPARATOR = re.compile(r"\s*[,;]\s*")  # between the numbers of one bracket
# the words after a citation up to its clause's end, a decimal point kept (#1306)
_CLAUSE = re.compile(r"(?:[^,;:!?()\[\]{}.\n]|\.(?=\d))*")
_NUMBER_START = re.compile(r"[-−+]?\d")
_TWO_NUMBERS = re.compile(r"\s*(?P<first>\d+)\s*(?P<mark>[,;])(?P<space>\s*)(?P<last>\d+)\s*")
# a square bracket of two whole numbers separated by ",", ";" or a dash: an interval after
# an interval word ("IQR [1, 3]", "range [1–3]"), never a single number ("range [1]") or a
# list of three ("range [1, 2, 3]") (#2578)
_INTERVAL_PAIR = re.compile(r"\s*\d+\s*(?:[,;]|[-–—])\s*\d+\s*\Z")
# ... and any two-number interval in an earlier bracket of a joined chain, including decimals,
# signed bounds, or numbers already read as words on a second run ("1 Komma 2", "1 point 0",
# "minus 1", "1 to 3", "1 bis 3")
_CHAIN_BOUND = r"(?:[−-]|minus\s+)?(?:\d+(?:[.,]\d+|\s+(?:point|komma)(?:\s+\d)+)?|[.,]\d+)"
_CHAIN_INTERVAL = re.compile(
    rf"\s*{_CHAIN_BOUND}\s*(?:[,;]|[-–—]|to|bis)\s*{_CHAIN_BOUND}\s*\Z",
    re.IGNORECASE,
)
# a two-word or hyphenated bounds name before an interval bracket: "min–max", "min/max" (read
# "min and max" / "min und max" on a second run), "Min.–Max.", "min, max", "Q1–Q3" (#2578)
_BOUNDS_NAME = re.compile(
    r"(?<![^\W\d_])(?:"
    r"min(?:imum)?\.?\s*(?:[-–—−/,]|to|and|or|bis|und|oder)\s*max(?:imum)?\.?"
    r"|q1\s*(?:[-–—−/,;]|to|and|or|bis|und|oder)\s*q3"
    r")\s*:?\Z",
    re.IGNORECASE,
)
# confidence-interval words that already protect any bracket after them (pinned by existing
# tests, and matched by the statistics step's spoken form "confidence interval(s)" /
# "Konfidenzintervall(e)" so a second run decides the same, D-577)
_CI_SINGLE_WORDS = {
    "en": frozenset(("ci", "cis")),
    "de": frozenset(("ki", "kis", "ci", "cis", "konfidenzintervall", "konfidenzintervalle")),
}
_CONFIDENCE_INTERVAL_EN = re.compile(r"(?<![^\W\d_])confidence\s+intervals?\s*:?\Z", re.IGNORECASE)
# interval abbreviations ambiguous on their own ("UI" = user interface, "PI" = policy
# iteration), accepted as intervals only right after a percentage ("95% UI [1, 3]")
_PERCENT_INTERVAL_WORDS = frozenset(("pi", "pis", "ui", "uis"))
_PERCENT_TOKEN = re.compile(r"(?:%|percent|prozent)\Z", re.IGNORECASE)
# hyphenated English adjectives ("long-range", "short-range") are never interval labels
_NO_HYPHEN_TAIL = frozenset(("range", "ranges"))
_MAX_JOINED_INTERVALS = 8
_LOWER_NEXT = re.compile(r"\s+[a-zß-öø-ÿ]")  # "übertrifft" too (#2592), no Greek symbol
_LOWER = re.compile(r"[a-zß-öø-ÿ]")
_NEXT_WORD = re.compile(r"\s+([^\W\d_]+)")
_FIRST_WORD = re.compile(r"\s*([^\W\d_]+)")
# what may follow a citation that makes a whole heading: "[1]", "[1]." (#1281)
_HEADING_END = re.compile(r"[\s.:!?]*\Z")
_AFTER_START = re.compile(r"[.!?,;:]+(?:\s+|\Z)")
_LOOK_BACK = 300  # characters looked at before a bracket, so a long block costs linear time
# a number and the word right before it, glued or apart ("Abb.2", "Tabelle 2"), with what
# follows a full stop inside that word as the units step judges a label (".Tabelle 2", #1362)
_NUMBER_END = re.compile(r"\d(?:[\d.,]*\d)?\Z")
_WORD_END = re.compile(r"([^\W\d_][\w.]*)\s*\Z")
_AFTER_INNER_STOP = re.compile(r"\A.*\.(?=[^\W\d_])")
_FOUR_DIGITS = re.compile(r"\d{4}|\d\.\d{3}")  # a year, printed or as German groups it
_GLUES = ".,0123456789"  # what a removal must not join to a digit after it (#308)
_ARROW_REACH = 16  # characters looked at on each side of a removal for a glued arrow (#2166)
_CLOSE_AHEAD = re.compile(r"\s*\)")
# where the clause of a citing verb starts: after the last of these (#1426)
# a bracket with none inside, and what a phrase that opens a clause cannot hold (#2591)
_INNERMOST = re.compile(r"\([^()\[\]]*\)|\[[^()\[\]]*\]")
_PHRASE_STOP = re.compile(r"[;:!?()\[\]]")
_FULL_STOP = re.compile(r"\.\s+")
# the rest of a place or a date after a comma: "In Berlin, Germany,", "In May, 2019,"
_NAME_PART = re.compile(r"\s*(?:(?![_\Wa-zß-öø-ÿ])[\w.’'-]+\s*){1,3}\Z")
_PHRASE_PARTS = 4  # how many parts set off by commas a phrase may have
_CLAUSE_START = re.compile(r"[,;:!?()\[\]]|\.(?=\s)")
_PLAIN_YEAR = re.compile(r"\s+(?:1[5-9]\d\d|20\d\d)\s*")  # a year alone, no comma or letter
_COMMA_YEAR = re.compile(r"\s*,\s*(?:1[5-9]\d\d|20\d\d)\s*")  # ", 2019"
# a year and a number with no page word: after a season or a month it may be a day or a count
_YEAR_NUMBER = re.compile(rf"\s*,?\s+(?:1[5-9]\d\d|20\d\d)\s*[,:]\s*{_BARE_PAGE}\s*")
_FULL_STOP_INSIDE = re.compile(r"[\d)]\s*\.\s*\Z")  # "(See Smith (2019).)", not "n.d."


_SLASHED = re.compile(r"(\d{4})[a-z]?/(\d{4})")


# characters before a glued citation in which a definition with its long form in the bracket is
# looked for ("MLP (Multi-Layer Perceptron)[3]")
_LOOK_DEFINITION = 500


def _after_long_form(text: str, edge: int, language: str) -> bool:
    """True if `text[:edge]` ends with a definition whose bracket holds the long form, as the
    acronyms step finds one: "MLP (Multi-Layer Perceptron)" (#2640). It is found in the text
    alone, so no other step's readings are asked."""
    before = text[max(0, edge - _LOOK_DEFINITION) : edge]
    return any(
        found.short_first and found.end == len(before)
        for found in find_definitions(before, language)
    )


def _after_short_form(text: str, edge: int) -> bool:
    """True if `text[:edge]` ends with a round bracket right after a word, holding only a short
    form of the shape the acronyms step defines: 2 to 10 letters (not counting one hyphen or a
    plural "s" after an uppercase letter), with at least two uppercase letters (#2065)."""
    match = _SHORT_FORM_BRACKET.search(text[max(0, edge - 24) : edge])
    if match is None:
        return False
    held = match.group(1)
    stem = held[:-1] if held.endswith("s") and held[-2].isupper() else held
    letters = stem.replace("-", "").replace("\u2010", "")
    return 2 <= len(letters) <= 10 and sum(map(str.isupper, stem)) >= 2


def _no_period(text: str) -> bool:
    """A slashed year is the year of the edition used only when it is more than a year later:
    "2019/2020" is a winter term or a season, never a reprint (#481)."""
    return all(int(b) - int(a) > 1 for a, b in _SLASHED.findall(text))


# ---- page references of two editions (#650, D-812) ----
_EDITION_YEAR = r"(?:1[5-9]\d\d|20\d\d)"
# a year, maybe with a letter, a slash and a year: "1988/2019", "1974a/2004"
_EDITION_PAIR = re.compile(
    rf"(?<![\w/.,])(?P<first>{_EDITION_YEAR})[a-z]?/(?P<later>{_EDITION_YEAR})(?![\w/]|[.,]\d)"
)
# a round bracket with no bracket inside it
_ROUND = re.compile(r"\(([^()\[\]]{1,200})\)")
_PAGE_PAIR = re.compile(r"\s*(?P<first>[1-9]\d{1,3})/(?P<second>[1-9]\d{1,3})\s*\Z")
_YEAR_PAGE = rf"(?P<year>{_EDITION_YEAR})\s*,\s*(?P<page>[1-9]\d{{0,3}})"
_ANY_YEAR_PAGE = rf"{_EDITION_YEAR}\s*,\s*[1-9]\d{{0,3}}"
_YEAR_PAGES = re.compile(rf"\s*{_ANY_YEAR_PAGE}(?:\s*;\s*{_ANY_YEAR_PAGE})*\s*\Z")
_ONE_YEAR_PAGE = re.compile(_YEAR_PAGE)
# signs before which a bracket is maths, not a page reference, besides `_MATHS_SIGNS`
_MORE_SIGNS = "+−·*/~"
# a citation of two editions holds parts of years, maybe after names, and each may end in
# its pages after "," or ":": a page pair, a range or a page, in German maybe after a page
# word; or, after an edition pair, in one word naming a part of the book ("Vorwort", #1414)
_EDITION_YEARS = re.compile(rf"\s*{_EDITION_YEAR}[a-z]?(?:/{_EDITION_YEAR}[a-z]?)?\s*\Z")
_EDITION_PAGE = r"[1-9]\d{0,3}"
_EDITION_TAIL = re.compile(
    rf"\s*[,:]\s*(?P<word>(?:(?<![^\W\d_])S\.|\bSeiten?)\s*)?(?P<pages>(?P<first>{_EDITION_PAGE})"
    rf"(?:/(?P<second>{_EDITION_PAGE})|\s*[-–]\s*(?P<last>{_EDITION_PAGE}))?)\s*\Z"
)
_EDITION_WORD_TAIL = re.compile(r"\s*,\s*[^\W\d_]+\.?\s*\Z")
_SLASHED_YEARS = re.compile(rf"{_EDITION_YEAR}[a-z]?/{_EDITION_YEAR}")
# names before a year as the numbers step tells them, which has no citation parser: words
# of letters, joined by spaces, full stops, commas, slashes, "&", hyphens and apostrophes
_NAMED_YEARS = re.compile(
    rf"\s*[^\W\d_](?:[^\W\d_]|[ .,/&'’\-])*?[\s,]\s*{_EDITION_YEAR}[a-z]?"
    rf"(?:/{_EDITION_YEAR}[a-z]?)?\s*\Z"
)
# a page word before a page pair, read with the pair where the document cites two editions:
# "S. 153/150" is "Seite 153 beziehungsweise 150" (German only; #1414)
_PAGE_WORD_PAIR = re.compile(
    r"(?:(?<![^\W\d_])S\.|\bSeiten?)\s*"
    r"(?P<pair>(?P<first>[1-9]\d{1,3})/(?P<second>[1-9]\d{1,3}))(?![\d/]|[.,]\d)"
)


@dataclass(frozen=True)
class _EditionPart:
    """A ";"-part of a citation of two editions, its places counted in the bracket's inside:
    its head (years, maybe after names) and the pages after it, if any."""

    head: tuple[int, int]
    named: bool  # names stand before the years
    paired: bool  # the head holds a year pair: "1988/2019"
    pages: re.Match[str] | None = None  # its `_EDITION_TAIL`
    worded: bool = False  # it ends in a word naming a part of the book: "Vorwort"


def _edition_parts(
    inside: str, language: str, named: Callable[[int, int], bool]
) -> list[_EditionPart] | None:
    """The parts of a bracket's inside if every ";"-part is one of a citation of two
    editions (#1414), else None; `named` tells whether a span of the inside is names and
    years."""
    parts = []
    start = 0
    for end in [*(at for at, char in enumerate(inside) if char == ";"), len(inside)]:
        part = _edition_part(inside, start, end, language, named)
        if part is None:
            return None
        parts.append(part)
        start = end + 1
    return parts


def _edition_part(
    inside: str, start: int, end: int, language: str, named: Callable[[int, int], bool]
) -> _EditionPart | None:
    def head(at: int) -> _EditionPart | None:
        piece = inside[start:at]
        if not piece.strip() or not _no_period(piece):
            return None
        paired = _SLASHED_YEARS.search(piece) is not None
        if _EDITION_YEARS.match(piece):
            return _EditionPart((start, at), named=False, paired=paired)
        if named(start, at):
            return _EditionPart((start, at), named=True, paired=paired)
        return None

    whole = head(end)
    if whole is not None:
        return whole
    tail = _EDITION_TAIL.search(inside, start, end)
    if tail is not None and _edition_pages(tail, language):
        found = head(tail.start())
        return None if found is None else _EditionPart(found.head, found.named, found.paired, tail)
    worded = _EDITION_WORD_TAIL.search(inside, start, end)
    if worded is not None:
        found = head(worded.start())
        if found is not None and found.paired:
            return _EditionPart(found.head, found.named, paired=True, worded=True)
    return None


def _edition_pages(tail: re.Match[str], language: str) -> bool:
    """True if a tail's pages are pages: a page pair passes the pair test, a range rises,
    and no page or range is years; a page word is only German's (#1414)."""
    if tail["word"] and language != "de":
        return False
    numbers = [n for n in (tail["first"], tail["second"], tail["last"]) if n]
    if all(re.fullmatch(_EDITION_YEAR, n) for n in numbers):
        return False
    if tail["second"]:
        return _page_pair(int(tail["first"]), int(tail["second"]))
    return not tail["last"] or int(tail["first"]) < int(tail["last"])


def _edition_cites(parts: Sequence[_EditionPart], after_names: bool) -> bool:
    """True if a bracket of `parts` is a citation of two editions that goes whole (#1414):
    it has pages, a name with a year or a name before it, and pages or a year pair; a part
    ending in a word goes only with a name ("Heydorn (1988/2019, Vorwort)")."""
    if any(part.worded and not (after_names or part.named) for part in parts):
        return False
    if not (after_names or any(part.named or part.pages for part in parts)):
        return False
    return any(part.pages or part.paired for part in parts)


def edition_signal(document: Document) -> bool:
    """True if the document cites two editions of a work somewhere: a matched bracket
    holding a year, a slash and a year more than one year later ("(1988/2019)", "(Heydorn
    1974/2004, S. 12)", and a period such as "(1914/1918)" too). Only then is a bare pair of
    pages a page reference (D-812); "2019/2020" is a term or a season (#481). Brackets are
    matched over the whole block, so a removal inside a long bracket never brings a pair
    into one on a second run: the signal may go then, never come, and every reference it
    lets this run find is removed or read in words, so a second run without it reads the
    same."""
    return any(_edition_pair_in_brackets(block.text) for block in document.blocks)


def _edition_pair_in_brackets(text: str) -> bool:
    pairs = [
        match.start()
        for match in _EDITION_PAIR.finditer(text)
        if int(match["later"]) - int(match["first"]) > 1
    ]
    if not pairs:
        return False
    # the outermost matched brackets in text order: each pair is inside one of them or none
    spans = [(node.open, node.close) for node in brackets(text)]
    opens = [open_at for open_at, _ in spans]
    for at in pairs:
        found = bisect.bisect_right(opens, at) - 1
        if found >= 0 and at < spans[found][1]:
            return True
    return False


def _page_pair(first: int, second: int) -> bool:
    """The pair test: the same passage in two editions lies on pages close to each other,
    the second at most a quarter below the first or a tenth above it: "153/150", "145/150",
    not "12/15" or "120/80"."""
    return second <= first <= second * 4 / 3 or first < second <= first * 1.1


def _bare(text: str, open_at: int, language: str) -> bool:
    """True if the bracket at `open_at` stands on its own: not glued to a word or bracket
    ("f(153/150)") and not after a maths sign ("x = (153/150)", "x × (153/150)"), nor after
    the words the statistics, units or numbers step reads one with, as a second run sees it
    ("x equals (153/150)", "x times (153/150)", "x ungefähr (153/150)")."""
    if open_at and not text[open_at - 1].isspace() and text[open_at - 1] not in "„“”\"'’»«":
        return False
    # "⇐= (153/150)" is judged as "⇐ (153/150)", as a second run sees it (#2180)
    before = one_arrow_at_end(text[max(0, open_at - _LOOK_BACK) : open_at].rstrip())
    if not before:
        return True
    if before[-1] in _MATHS_SIGNS or before[-1] in _MORE_SIGNS:
        return False
    return not _said_sign(language).search(before)


@cache
def _said_sign(language: str) -> re.Pattern[str]:
    phrases = {
        said
        for step in ("statistics", "units", "numbers")
        for said in words_of(step, language).signs.values()
    }
    ordered = sorted(phrases, key=len, reverse=True)
    return re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, ordered))})\Z", re.IGNORECASE)


def page_reference(inside: str) -> bool:
    """True if a bare round bracket's inside is a page reference of two editions: a page
    pair ("153/150") or groups of a year and a page ("1998, 195; 2019, 150"). It counts only
    in a document with an `edition_signal`."""
    pair = _PAGE_PAIR.match(inside)
    if pair is not None:
        first, second = int(pair["first"]), int(pair["second"])
        both_years = all(re.fullmatch(_EDITION_YEAR, n) for n in (pair["first"], pair["second"]))
        return not both_years and _page_pair(first, second)
    return bool(_YEAR_PAGES.match(inside))


def edition_readings(text: str, language: str, signal: bool) -> list[Candidate]:
    """With the `signal`, the readings of page references ("(153/150)" as "(page 153, or
    150)", "(1998, 195)" as "(1998, page 195)"), as the numbers step proposes them where
    citations are read; with citations removed, the citation step's removal wins (#650,
    D-812). A bracket of years stays as printed, as other citations do where they are read."""
    if not signal:
        return []
    language = "de" if language.split("-", 1)[0].lower() == "de" else "en"
    words = WORDS[language]
    page, join = words.page_words[0], words.edition_join
    found = []
    for match in _ROUND.finditer(text):
        inside, offset = match[1], match.start(1)
        if not _bare(text, match.start(), language):
            continue
        if not page_reference(inside):
            found += _cited_pages(inside, offset, language, match.group())
            continue
        start = offset + len(inside) - len(inside.lstrip())
        end = offset + len(inside.rstrip())
        pair = _PAGE_PAIR.match(inside)
        if pair is not None:
            said = f"{page} {pair['first']}{join} {pair['second']}"
        else:
            said = "; ".join(
                f"{one['year']}, {page} {one['page']}" for one in _ONE_YEAR_PAGE.finditer(inside)
            )
        reason = f'page reference "{_printed(match.group())}" read as "{said}" (D-812)'
        found.append(Candidate(start, end, said, reason))
    if language == "de":
        for pair in _PAGE_WORD_PAIR.finditer(text):
            first, second = pair["first"], pair["second"]
            if all(re.fullmatch(_EDITION_YEAR, n) for n in (first, second)):
                continue
            if not _page_pair(int(first), int(second)):
                continue
            said = f"{first}{join} {second}"
            reason = f'page pair "{_printed(pair.group())}" read as "{said}" (D-812, #1414)'
            found.append(Candidate(pair.start("pair"), pair.end("pair"), said, reason))
    return found


def _cited_pages(inside: str, offset: int, language: str, printed: str) -> list[Candidate]:
    """The readings of the pages in a citation of two editions, where citations are read:
    "(1988/2019, 153/150)" as "(1988/2019, Seite 153 beziehungsweise 150)", "(1998,
    195–197)" as "(1998, Seite 195 bis 197)"; the years stay as printed, and pages after a
    page word are read with it (#1414)."""

    def named(start: int, end: int) -> bool:
        return _NAMED_YEARS.match(inside[start:end]) is not None

    parts = _edition_parts(inside, language, named)
    if parts is None or not _edition_cites(parts, after_names=True):
        return []
    words = WORDS[language]
    page, join = words.page_words[0], words.edition_join
    found = []
    for part in parts:
        tail = part.pages
        if tail is None or tail["word"]:
            continue
        if tail["second"]:
            said = f"{page} {tail['first']}{join} {tail['second']}"
        elif tail["last"]:
            said = f"{page} {tail['first']} {wording_for(language).range_to} {tail['last']}"
        else:
            said = f"{page} {tail['first']}"
        what = f'page "{tail["pages"]}" of the citation "{_printed(printed)}"'
        reason = f'{what} read as "{said}" (D-812, #1414)'
        start, end = offset + tail.start("pages"), offset + tail.end("pages")
        found.append(Candidate(start, end, said, reason))
    return found


def _years(words: CitationWords) -> str:
    """Years or their stand-ins, joined by commas: "2016a,b", "2019, in press"; a year may
    carry the year of the edition used after a slash: "1974/2004" (#455, D-719)."""
    one = rf"(?:{_YEAR}(?:/{_YEAR})?|{words.undated})"
    return rf"{one}(?:\s*,\s*{one})*"


def _locator(words: CitationWords) -> str:
    """Places in the source after its year: ", p. 8", ", Chapter 9", or a page after a colon or
    with no page word: ": 8", ", 8–10" (#2846)."""
    bare = rf"{_BARE_PAGE}(?:\s*(?:{words.joins})\s*{_BARE_PAGE})?"
    bare += rf"|{_BARE_ROMAN}"
    after_comma = rf"{words.locators}|{words.emphasis}|{bare}"
    return rf"(?:\s*,\s*(?:{after_comma})|\s*:\s*(?:{words.page}|{bare}))*"


def _page_after(words: CitationWords) -> re.Pattern[str]:
    """A page after a citation's year: ", S. 1", ", p. 5" (#455), ", 121", ": 5" (#2846)."""
    return re.compile(rf"\d[a-z]?\s*[,:]\s*(?:(?:{words.page_lead})\s*\S|{_BARE_PAGE})")


def _authors(words: CitationWords) -> str:
    """Names joined by commas, "and" or a slash ("Heydorn/Koneffke", #455), each group maybe
    with "et al." after it."""
    words_only = words.joins.replace("|&", "").replace(r"\.", "")  # "and", "und|u"
    name_word = rf"(?!(?:{words_only}|et)\b){_WORD}"
    group = rf"{name_word}(?:[ \t]+{name_word}|\s*-\n{_LETTER}+)*(?:\s+(?:{words.others}))?"
    joins = words.joins
    return rf"{group}(?:\s*,\s*(?:(?:{joins})\s+)?{group}|\s+(?:{joins})\s+{group}|/{group})*"


def _part_pattern(words: CitationWords) -> re.Pattern[str]:
    leads = "|".join(
        re.escape(lead).replace(r"\ ", r"\s+") for lead in sorted(words.lead, key=len, reverse=True)
    )
    years, locator = _years(words), _locator(words)
    return re.compile(
        # a join word after the ";" before it: "(Smith, 2019; and Lee, 2018)", also after
        # lead words an inner citation's removal leaves: "(e.g. ; and Lee, 2018)" (#415)
        rf"\A\s*(?:(?:{words.and_word}|&)\s+)?(?:(?:{leads})\s+)*"
        rf"(?:(?:{words.and_word}|&)\s+)?(?P<authors>{_authors(words)})"
        rf"(?:\s*\(\s*{years}{locator}\s*\)|\s*,?\s+{years}{locator}|\s*,\s*{years}{locator})"
        # a full stop may end the part: "(See Smith (2019).)" (D-447, #145)
        rf"(?P<tail>{locator})\s*\.?\s*\Z",
        re.IGNORECASE,
    )


def _same_place(words: CitationWords) -> re.Pattern[str]:
    """A part that stands for the citation before it, maybe with its own place: "ibid.",
    "see ibid., 45", "ebd., S. 45" (#2857)."""
    leads = "|".join(re.escape(lead).replace(r"\ ", r"\s+") for lead in words.lead)
    return re.compile(
        rf"\s*(?:(?:{leads})\s+)*(?P<same>{words.same})(?:\s*{_BARE_PAGE})?{_locator(words)}\s*\.?\s*",
        re.IGNORECASE,
    )


def author_year_bracket(inside: str, language: str) -> bool:
    """True if every ";"-part of what a bracket holds is shaped as an author-year citation in
    `language` ("see Smith et al., 2019, p. 8") and names authors as these rules accept them,
    whatever stands around the bracket: the statistics step looks past such a bracket after
    an arrow, which has no operand where only citations follow it (#1302)."""
    part, not_names, page_after = _part_rules(language)
    words = WORDS[language]
    for piece in inside.split(";"):
        match = part.match(piece)
        if match is None or not _no_period(piece):
            return False
        after = piece[match.end("authors") :]
        acronym = after.lstrip().startswith(",") or page_after.search(after) is not None
        if not _names_cite(match["authors"], words, not_names, acronym, language):
            return False
    return True


@cache
def _abbreviation_words(language: str) -> frozenset[str]:
    """Single words that an abbreviation in `language` is read as, lower case, where the
    printed abbreviation is no author name ("maximal", "nummer", "abbildung", "figure", …):
    so "(Maximal 1500)" and "(Abbildung 1998)" are no author-year citations on a second run
    (#2224)."""
    return frozenset(
        entry.reads.lower()
        for entry in abbreviation_list(language) or ()
        if entry.reads and " " not in entry.reads and all("." in form for form in entry.printed)
    )


@cache
def _part_rules(language: str) -> tuple[re.Pattern[str], frozenset[str], re.Pattern[str]]:
    """What `author_year_bracket` judges a part with, as `_Rules` does."""
    words = WORDS[language]
    not_names = frozenset({*words.other_words, *re.sub(r"\\", "", words.joins).split("|")})
    return _part_pattern(words), not_names, _page_after(words)


def _names_cite(
    authors: str, words: CitationWords, not_names: Set[str], acronym: bool, language: str
) -> bool:
    """True if the authors of a part are names: no month first, each a name or a particle,
    or an acronym where `acronym` allows one ("(WHO, 2020)", #455); not where all of them are
    what an abbreviation is read as ("(Maximal 1500)", #2224), nor where they are places or
    events ("(Paris, 2015)", #2803)."""
    if names_a_place_or_event(authors, language):
        return False
    tokens = [
        token.rstrip(",")
        for token in re.split(r"\s+|(?<=,)|/", authors.replace("-\n", "-"))
        if token.strip(",")
    ]
    names = [t for t in tokens if t.lower() not in not_names]
    if not names or names[0].lower().rstrip(".") in words.months:
        return False
    if _abbreviation_words(language).issuperset(name.lower() for name in names):
        return False
    for name in names:
        if name.lower() in words.particles:
            continue
        if not _is_name(name) and not (acronym and re.fullmatch(r"[A-Z]{2,6}", name)):
            return False
    return True


def _leads(words: CitationWords) -> str:
    return "|".join(
        re.escape(lead).replace(r"\ ", r"\s+") for lead in sorted(words.lead, key=len, reverse=True)
    )


def _numeric_aside_pattern(words: CitationWords) -> re.Pattern[str]:
    leads = _leads(words)
    bracket = rf"(?:(?:{leads})\s+)*\[(?:{_NUMERIC.pattern[:-2]}|{_KEYS.pattern[:-2]})\]"
    joins = words.joins.replace("|&", "")
    return re.compile(rf"\s*{bracket}(?:\s*(?:,|;|{joins})\s*{bracket})*\s*\Z", re.IGNORECASE)


@dataclass
class _Bracket:
    open: int  # index of "(" or "["
    close: int  # index of ")" or "]"
    children: list[_Bracket] = field(default_factory=list)


@dataclass(frozen=True)
class _RunItem:
    """A citation as decided alone, which a run with citations of the other kind joins (#111)."""

    start: int
    end: int
    needed: bool  # by its own rule: the run's first item decides the run
    spoken: str = ""  # a numeric citation's reading
    names: tuple[tuple[int, int], ...] = ()  # an author-year citation's names, spans of text
    # where the words before it were read, if a removal before it moved that back (#1392)
    judged: int | None = None
    plain: str = ""  # its reading without the capital a sentence's start gives it (#1392)
    # the edits of a bracket whose short form stays and whose citation is an aside, which
    # a run takes in as its one bracket that keeps text: "(RNNGs; Dyer et al., 2016) and
    # (Lee, 2020)" (#2016), "(Smith, 2019) and (Dyer et al., 2016; RNNGs)" (#2141)
    kept: tuple[_Found, ...] = ()
    # a bracket that stays as printed, which a run takes in where a join word sets it
    # apart: "(RNN) and (Lee, 2020)" (#2141)
    whole: bool = False

    @property
    def place(self) -> int:
        """Where a second run finds it: past the removals right before it."""
        return self.start if self.judged is None else self.judged

    @property
    def keeps(self) -> bool:
        """True if the bracket keeps text of its own, which an aside run leaves standing."""
        return self.whole or bool(self.kept)


@dataclass
class _NestScan:
    """Where a left-to-right read of a nest's items stands (`_Rules._nest`, #626)."""

    items: int = 0  # items read so far
    join: str = ""  # the join read since the last item: "or", "and" (a word, "&", "/"), ","
    last_child: bool = False  # the last item is an inner bracket

    def joined(self, kind: str) -> None:
        """Read a join of `kind`; a join word outweighs a mark, "or" outweighs "and", and
        "and/or" both. Any other kind is a word read as printed ("sowie"), weighed as "and"."""
        order = ("", ",", "and", "or", "and/or")
        self.join = max(self.join, kind, key=lambda k: order.index(k if k in order else "and"))

    def item(self, joins: list[str], *, child: bool) -> bool:
        """Read one item, the join before it into `joins`; False if nothing sets it apart
        from the one before."""
        if self.items:
            if self.join:
                joins.append(self.join)
            elif child and self.last_child:
                # white space alone, as any other own text between them is a join or an item
                # that set `join`, or no nest: "((Smith, 2019) (Lee, 2018))" (#415)
                joins.append(",")
            else:
                return False
        self.items += 1
        self.join = ""
        self.last_child = child
        return True


# a code of letters and digits, maybe joined by "-" or "/", with a run of five digits or more:
# "0801700", "DMS-1912345", "01IS18026A"; not "OPP-115", "COVID-19", "12,345" or "12 345"
_IDENTIFIER = r"(?=[^\W_]*(?:[-/][^\W_]+)*?\d{5})[^\W_]+(?:[-/][^\W_]+)*"


def _identifiers_pattern(words: CitationWords) -> re.Pattern[str]:
    """A bracket's inside that is only identifiers, each maybe after a funding word (#285)."""
    # "(25000)" counts people: a round number needs a funding word to be one (#2799)
    one = rf"(?:(?:{words.funding})\s*|(?![1-9]\d{{2,6}}00(?![\w/-]))){_IDENTIFIER}(?![^\W_])"
    join = rf"\s*(?:[,;&]|{words.and_word}\b)\s*"
    return re.compile(rf"\s*{one}(?:{join}{one})*\s*\Z", re.IGNORECASE)


def brackets(text: str) -> list[_Bracket]:
    """The matched round and square brackets of a text as a tree, outermost first."""
    stack: list[tuple[int, str, list[_Bracket]]] = []
    roots: list[_Bracket] = []
    for position, char in enumerate(text):
        if char in "([":
            stack.append((position, char, []))
        elif char in ")]" and stack and stack[-1][1] == "(["[")]".index(char)]:
            opened, _, children = stack.pop()
            node = _Bracket(opened, position, children)
            (stack[-1][2] if stack else roots).append(node)
        elif char in ")]":
            # an unmatched closing bracket: brackets still open below it stay open
            continue
    while stack:  # unclosed brackets: their matched children count on their own
        _, _, children = stack.pop()
        (stack[-1][2] if stack else roots).extend(children)
    roots.sort(key=lambda node: node.open)
    return roots


class CitationStep(TextStep):
    """Remove citations that are asides; read briefly the ones the sentence needs."""

    id = "citations"
    languages = ("en", "de")
    category = Category.CITATIONS
    stage = Stage.INLINE

    def find(self, document: Document, context: StepContext) -> list[Edit]:
        return self.examine(document, context).edits

    def examine(self, document: Document, context: StepContext) -> Findings:
        rules = _Rules(
            context.language,
            listed_keys(document),
            editions=edition_signal(document),
            # with links switched off a link is read: no join word goes past it (#628)
            links_read=Category.LINKS in context.switched_off,
            abbreviations_read=Category.ABBREVIATIONS not in context.switched_off,
        )
        # read as a second run reads (its row): without hidden runs (#434), dropped accents
        # (#127), an accent joined to its letter as that one letter ("´Marasovic", #1329),
        # and the footnote and affiliation marks later steps remove, so "CI¹ [1, 2]" stays an
        # interval (#341), and the superscript citations, which are among the marks
        run = second_run(self.id, document, context)
        edits = []
        doubts: list[Doubt] = []
        for view in run.blocks():
            index, block = view.index, view.block
            if not block.text.strip():
                continue
            links = _moved(view.through("links").unread(Unread.LINKS), view.kept)
            spaced = _spaced_past_accents(view, context.language)

            def made(
                forced: Mapping[int, bool] | None = None,
                *,
                view: BlockView = view,
                links: list[tuple[int, int]] = links,
                spaced: frozenset[int] = spaced,
            ) -> list[Edit]:
                return view.edits(
                    lambda read: [
                        Edit(Span(view.index, start, end), kind, reason, self.id, replacement)
                        if kind is EditKind.REPLACE
                        else Edit(Span(view.index, start, end), kind, reason, self.id)
                        for start, end, kind, replacement, reason in rules.block(
                            read,
                            links,
                            forced,
                            heading=view.block.kind is BlockKind.HEADING,
                            spaced=spaced,
                        )
                    ]
                )

            found = made()
            if 0 < len(rules.spots) <= _BLOCK_DOUBTS:
                found, raised = self._with_doubts(view, dict(rules.spots), found, made, context)
                doubts += raised
            edits += found
            for start, end in run.whole(Unread.SUPERSCRIPT_CITATIONS).get(index, ()):
                printed = block.text[start:end].strip()
                reason = (
                    f'superscript citation "{printed}" is not read; the numbered reference '
                    "list holds it (TP-03)"
                )
                edits.append(Edit(Span(index, start, end), EditKind.REMOVE, reason, self.id))
        return Findings(edits, tuple(doubts))

    def _with_doubts(
        self,
        view: BlockView,
        spots: Mapping[int, tuple[int, bool]],
        found: list[Edit],
        made: Callable[[Mapping[int, bool]], list[Edit]],
        context: StepContext,
    ) -> tuple[list[Edit], list[Doubt]]:
        """A block's edits under the context's choices, and its doubts: one for each bracket
        of `spots` (where it opens in the text read: its end, and whether the rule dates it)
        that reads differently as the other of the two; `found` are the rule's own edits and
        `made` the edits with brackets forced to date (True) or cite (False).

        A doubt's span holds the bracket and every edit that differs when it alone is read
        the other way, so a neighbour that goes with it ("Lee (Sommer, 2019) (2019)") is
        inside it; the span is found without any choice, so the id never hangs on one. Two
        doubts whose spans would overlap are not raised: the rule decides there, as it does
        in a block with more than `_BLOCK_DOUBTS` such brackets."""
        own = set(found)
        raised: list[tuple[int, Doubt]] = []
        for at, (end, dated) in sorted(spots.items()):
            changed = own ^ set(made({at: not dated}))
            if not changed:
                continue  # both readings say the same: nothing to ask
            start, end = view.printed_span(at, end)
            span = Span(
                view.index,
                min(start, *(edit.span.start for edit in changed)),
                max(end, *(edit.span.end for edit in changed)),
            )
            raised.append(
                (
                    at,
                    Doubt(
                        doubt_id(self.id, _DOUBT, span),
                        self.id,
                        _DOUBT,
                        span,
                        _DOUBT_QUESTION,
                        _DOUBT_OPTIONS,
                        _DATES if dated else _CITES,
                    ),
                )
            )
        apart = [
            (at, doubt)
            for at, doubt in raised
            if not any(
                other is not doubt
                and other.span.start < doubt.span.end
                and doubt.span.start < other.span.end
                for _, other in raised
            )
        ]
        forced = {
            at: option == _DATES
            for at, doubt in apart
            if (option := context.chosen(doubt.id)) is not None
            and doubt.offers(option)
            and option != doubt.rule
        }
        return (made(forced) if forced else found), [doubt for _, doubt in apart]


_Found = tuple[int, int, EditKind, str, str]  # start, end, kind, replacement, reason


def _spaced_past_accents(view: BlockView, language: str) -> frozenset[int]:
    """The positions of the view's text a second run finds a space before: where lone
    accents the Unicode step drops after a letter read as words and a space stood ("3x¸[2]"
    is "3 times [2]" then, #2192). Only a gap in the view's text can hold them."""
    printed, kept = view.printed, view.kept
    return frozenset(
        at
        for at in range(1, len(view.read))
        if kept[at] - kept[at - 1] > 1 and spaced_past_dropped(printed, kept[at], language)
    )


def _moved(spans: Sequence[tuple[int, int]], target: Sequence[int]) -> list[tuple[int, int]]:
    """Spans of the printed text in a reading of it that leaves characters out (its printed
    positions `target`): each covers what it covers there but the characters left out, and
    a span left with nothing goes."""
    moved = []
    for start, end in spans:
        if end <= start:
            continue
        first = bisect.bisect_left(target, start)
        last = bisect.bisect_left(target, end)
        if last > first:
            moved.append((first, last))
    return moved


def _last_letters(text: str) -> str:
    """The run of letters `text` ends with, past what is no letter or digit, lower case."""
    end = len(text)
    while end > 0 and not text[end - 1].isalnum():
        end -= 1
    start = end
    while start > 0 and text[start - 1].isalpha():
        start -= 1
    return text[start:end].lower()


class _Rules:
    def __init__(
        self,
        tag: str = "en",
        keys: frozenset[str] = frozenset(),
        links_read: bool = False,
        units_read: bool = True,
        abbreviations_read: bool = True,
        editions: bool = False,
    ) -> None:
        # the job's whole language tag ("de-AT"): its words are those of its language, but
        # the units step names a unit by the tag's region ("en-US" reads "meters", #1495)
        language = tag.split("-", 1)[0].lower()
        words = WORDS.get(language, WORDS["en"])
        self.units_tag = tag if language in ("en", "de") else "en"
        self.words = words
        self.editions = editions  # the document cites two editions: page pairs cite (D-812)
        self.links_read = links_read  # the links category is off: links stay in the script
        # False with the abbreviations category off: each abbreviation is heard as printed,
        # its full stop with it, so that full stop ends a sentence as after "etc." (#2358)
        self.abbreviations_read = abbreviations_read
        # False where the units step asks this step, so this step must not ask it in turn
        self.units_read = units_read
        self.keys = keys  # the keys the document's entries print (#254, #377)
        self.wording = wording_for(tag)
        self.abbreviations = ABBREVIATIONS.get(language, frozenset()) | words.abbreviations
        self.part = _part_pattern(words)
        self.numeric_aside = _numeric_aside_pattern(words)
        # the lead words right before a bracket of `numeric_aside`: "(see [1] and see [2])"
        self.leads_before = re.compile(rf"(?<!\w)(?:(?:{_leads(words)})\s+)+\Z", re.IGNORECASE)
        years = rf"{_years(words)}{_locator(words)}"
        self.years_only = re.compile(rf"\s*{years}\s*\Z", re.IGNORECASE)
        # ... or joined by ";" as by ",": "Smith (2019; 2021)" (#1413), "Heydorn (1998/2019;
        # 2001)" (#650)
        self.joined_years = re.compile(rf"\s*{years}(?:\s*;\s*{years})+\s*\Z", re.IGNORECASE)
        self.page_only = re.compile(rf"\s*(?:{words.page})\s*\Z")
        self.page_after = _page_after(words)
        self.same = _same_place(words)
        self.emphasis = re.compile(rf"\s*(?:{words.emphasis})\s*\.?\s*", re.IGNORECASE)
        # one source and its page: "[12, p. 3]", "[12, S. 3–5]", "[MH17, S. 3]" (#257, D-668)
        self.paged = re.compile(
            rf"\s*(?P<source>{_NUMBER}|{_KEY})\s*,\s*(?:{words.page_lead})\s*"
            r"(?P<first>[1-9]\d{0,4})(?:\s*[-–—]\s*(?P<last>[1-9]\d{0,4}))?\s*\Z"
        )
        # what joins two square brackets of a list: "[1], [2]", "[2] and [3]", "[2], and [3]"
        # (#257, #414); "or" joins no keys
        self.list_gap = re.compile(rf"\s*,\s*|(?:\s*,)?\s+(?P<join>{words.and_word})\s+")
        # ... or "or" between the items of a list of numbers: "[1], [2] or [3]" (#622), or a
        # word that joins as "or" does: "[1] bzw. [2]" (#2059), and "and/or", which says "or"
        # too, maybe with spaces around its slash (#2139)
        both = rf"{words.and_word}\s*/\s*{words.or_word}"
        ors = "|".join(map(re.escape, (words.or_word, *(word for word, _ in words.or_words))))
        ors += f"|{both}"
        self.or_gap = re.compile(rf"(?:\s*,)?\s+(?P<word>{ors})\s+")
        # "and/or" (German "und/oder") between an interval bracket and a citation (#2236)
        self.both_gap = re.compile(rf"(?:\s*,)?\s+{both}\s+", re.IGNORECASE)
        # how each word that joins as "or" does is read; "and/or" as printed, without spaces
        self.both_said = f"{words.and_word}/{words.or_word}"
        self.or_said = {
            words.or_word: words.or_word,
            **dict(words.or_words),
            self.both_said: self.both_said,
        }
        # ... or "&", which joins a list of numbers as "and" does: "[1], [2] & [3]" (#1401)
        self.ampersand_gap = re.compile(r"(?:\s*,)?\s*&\s*")
        self._lists: dict[int, list[_Bracket]] = {}  # this look only
        # what each list holds, as `_spoken` reads it
        self._insides: dict[int, str | tuple[str, ...]] = {}
        # the join word ("and", "or") of each list of two items, a pair (#257, #622)
        self._pair_joins: dict[int, str] = {}
        # each run of numeric brackets that holds a page and an "or", by its first bracket's
        # opening: its items and the join before each later one, for an aside (#2146)
        self._paged_or_runs: dict[int, tuple[list[list[_Bracket]], list[str | None]]] = {}
        # the last bracket, by its place in `_squares`, of a run past ";" that is no subject:
        # no later bracket of that run heads one either (#2151), this look only
        self._no_subject_until = -1
        self._following: dict[int, _Bracket] = {}  # the next bracket of a run, this look only
        # every square bracket of this look in text order, and each one's place (#634)
        self._squares: list[_Bracket] = []
        self._square_at: dict[int, int] = {}
        # what joins the brackets of a run kept as printed, whatever they hold (#634); ";" as
        # "," does (#1429)
        self.printed_gap = re.compile(
            rf"\s*[,;]\s*|(?:\s*,)?\s+(?:{words.and_word}|{ors})\s+|\s*[-–—]\s*"
            r"|(?:\s*,)?\s*&\s*"
        )
        self.pair_gap = re.compile(rf"\s+{words.and_word}\s+")
        phrases = "|".join(
            re.escape(phrase).replace(r"\ ", r"\s+") for phrase in words.before if " " in phrase
        )
        # a phrase of `before` at the end of the words before a bracket: "z. B. [1]" (#1396)
        self.before_phrase = re.compile(rf"(?:\A|\s)(?:{phrases or '(?!)'})\Z", re.IGNORECASE)
        self.short_pointer = re.compile(rf"(?:{words.short_pointers})\s*\Z")
        # ";" between square brackets, a join of a list only where the sentence needs it (#2151)
        self.semicolon_gap = re.compile(rf"\s*;\s*(?:(?P<join>{words.and_word})\s+)?")
        # a phrase that only opens its sentence or clause, up to a citation: "as in", "As shown
        # in", never a whole clause (#2581)
        opening = "|".join(
            re.escape(word)
            for word in sorted((words.before | words.refs) - words.imperatives, key=len)[::-1]
        )
        self.opening_phrase = re.compile(
            rf"(?<![\w-])(?:(?:{words.phrase_openers})(?:\s+[\w-]+){{0,6}}|(?:(?:{opening})\s+)*"
            rf"(?:{opening}))\s*\Z",
            re.IGNORECASE,
        )
        # "however" or "In 2019" before a comma and a citation: what opens the clause that the
        # citation is the subject of (#2580, #2591)
        self.opening = re.compile(
            rf"(?<![\w-])(?:(?P<word>{words.comma_words})(?=\s*\Z)"
            rf"|(?P<phrase>{words.openings})(?![\w-]))",
            re.IGNORECASE,
        )
        # "While" or ", but" before a citation that is the clause's subject (#2597)
        self.conjunction = re.compile(
            rf"(?<![\w-])(?:(?P<opens>{words.conjunctions})|{words.clause_joins})\s*\Z",
            re.IGNORECASE,
        )
        # an adverb phrase before the verb: "[2] in turn shows" (#2591)
        self.adverb_next = re.compile(rf"(?:{words.comma_words})(?![\w-])", re.IGNORECASE)
        # brackets joined into one run, each hidden by `_hidden`
        self.hidden_run = re.compile(
            rf"\0(?:(?:\s*,)?\s*(?:(?:{words.and_word}|{words.or_word}|&)\s*)?\0)*"
        )
        # what joins citations into one run (#111): a join, or a space or nothing (#1392);
        # "or" as "and" does (#622, #2015), and so the words that join as "or" does (#2059)
        # and "and/or" (#2139)
        run_words = "|".join(map(re.escape, (words.and_word, *words.run_words)))
        # what joins two intervals in a chain after an interval word ("ranges [1, 3] and [2, 4]",
        # #2578); ";" is excluded so a new clause's subject after ";" still reads
        self.interval_join = re.compile(
            rf"\s*,\s*|(?:\s*,)?\s+(?:{run_words}|{ors})\s+|(?:\s*,)?\s*&\s*"
        )
        self.run_gap = re.compile(
            rf"\s*[,;]\s*|(?:\s*,)?\s+(?:{run_words}|{ors})\s+|(?:\s*,)?\s*&\s*|\s*"
        )
        # ... and those of them that hold a word, the only ones that join a bracket that
        # stays as printed: a comma alone may be the sentence's own (#2141)
        self.run_word_join = re.compile(rf"(?:\s*,)?\s+(?:{run_words}|{ors})\s+|(?:\s*,)?\s*&\s*")
        # ... and a word of `run_words` alone, which joins no list (#1396)
        only = "|".join(map(re.escape, words.run_words)) or r"(?!)"
        self.run_word_gap = re.compile(rf"(?:\s*,)?\s+(?:{only})\s+")
        # ... and the second half of a pair frame after its first (#1401)
        self.frame_gaps = {
            head: re.compile(rf"\s+{_phrase(partner)}\s+") for head, partner in words.frames
        }
        self._run_items: dict[int, _RunItem] = {}  # this look only
        self._round_ends: set[int] = set()  # where the author-year ones end, this look only
        # a join word before and after a removal, which would read side by side (#628); an
        # "&" may be glued to the removal's end: "it &(Lee, 2019)& more" (#1286)
        either = words.join_words
        # "Smith (2019) and " before a bracket (#2900)
        self.joined_after_years = re.compile(
            rf"\((?P<years>[^()\[\]]*)\)(?:\[[^()\[\]]*\])?,?\s+(?:{either})\s+\Z"
        )
        self.join_after = re.compile(rf"(?:\s+(?:{either})|&)(?!\w)", re.IGNORECASE)
        self.join_before = re.compile(rf"\s+({either})\s*\Z", re.IGNORECASE)
        self._paired: set[int] = set()  # the later brackets of lists, this look only
        self._link_ends: dict[int, int] = {}  # where each link removal ends, this look only
        self._numbered: set[int] = set()  # the square brackets decided, this look only
        self.identifiers = _identifiers_pattern(words)
        leads = "|".join(
            re.escape(lead).replace(r"\ ", r"\s+")
            for lead in sorted(words.lead, key=len, reverse=True)
        )
        joins = rf"[,;]|&|\b{words.and_word}\b"
        # what a removal at a bracket's start may stand after, and what it then leaves hanging
        self.lead_before = re.compile(rf"\(\s*(?:(?:{leads})\s*)*\Z", re.IGNORECASE)
        # ... a full stop after it too, as at the block's start: "( [12]. (RNNGs))" is
        # "( (RNNGs))" (#1913); an ellipsis or a decimal point stays
        self.hung_ahead = re.compile(rf"\s*(?:{joins}|\.(?=\s))(?=\s*[^\s)\]])", re.IGNORECASE)
        # ... and one between two removals, which hangs before the text after the second
        self.hung_between = re.compile(rf"\s*(?:{joins})\s*", re.IGNORECASE)
        # a separator before a removal at a bracket's end
        self.hung_behind = re.compile(rf"\s*(?:{joins})\s*\Z", re.IGNORECASE)
        self.lead_only = {
            "",
            *(" ".join(_PUNCTUATION_ONLY.sub(" ", lead).split()) for lead in words.lead),
        }
        self.glued_page = re.compile(rf"[\[(]\s*(?:{words.page})\s*[\])]")
        self.dated = re.compile(rf"\b(?:1[5-9]\d\d|20\d\d)|{words.dated}|(?i:{words.same})")
        self.others_end = re.compile(rf"(\S+)\s+(?:{words.others})\s*\Z")
        self.pair_end = re.compile(rf"(\S+)\s+(?:{words.joins})\s+\S+\s*\Z")
        # what the last word of `_verb_object` ends with, for a quick "no" before most brackets
        self.verb_ends = {
            _last_letters(word)
            for listed in (words.initial_verbs, words.bare_verbs, words.participles, words.verbs)
            for word in listed
        }
        self.not_names = {*words.other_words, *re.sub(r"\\", "", words.joins).split("|")}
        # what sets off an inner bracket as an item of the bracket's list (#372, #415)
        self.item_after = re.compile(r"\s*[;,]")
        self.joined_part = re.compile(
            rf"\s*(?:(?:{leads})\s+)*(?:{words.and_word}|&)\s", re.IGNORECASE
        )
        self.item_separator = re.compile(rf"\s*(?:[;,]\s*)+(?:(?:{words.and_word}|&)\s+)?")
        self.item_before = re.compile(rf"[;,]\s*(?:(?:{words.and_word}|&)\s+)?\Z")
        # the lead words that may open a nest, and what sets its items apart (#626)
        self.nest_lead = re.compile(rf"\s*(?:(?:{leads})(?!\w)[\s,;:]*)*", re.IGNORECASE)
        nest_words = "|".join(map(re.escape, words.nest_words)) or r"(?!)"
        self.nest_join = re.compile(
            rf"\s*(?:;|(?<!\w)(?P<both>{words.and_word}/{words.or_word})(?!\w)|(?P<mark>[&/])"
            rf"|(?<!\w)(?P<word>{words.and_word}|{words.or_word})(?!\w)"
            rf"|(?<!\w)(?P<also>{nest_words})(?!\w))\s*",
            re.IGNORECASE,
        )
        self._nest_names: dict[int, tuple[list[tuple[int, int]], list[str]]] = {}  # this look
        self._whole: set[int] = set()  # brackets decided with all inside them, this look only
        self._intervals_of: tuple[str | None, frozenset[int]] = (None, frozenset())
        # a sign as the statistics step reads it counts as the sign: "x equals [12]" is "x =
        # [12]" after the first run, so a second run decides the same (#101)
        said = words_of("statistics", "de" if language == "de" else "en")
        phrases = sorted(set(said.signs.values()), key=len, reverse=True)
        self.said_sign = re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, phrases))})\Z")
        # ... and so does a sign the units step reads ("≈", "×" as "approximately", "times")
        # after a single letter, its operand: "x times [1]" (#1429); after a number it is a
        # factor ("In 4 times [2]", #1329) and after a word prose ("retention times [12]")
        operators = sorted(
            set(words_of("units", self.units_tag).signs.values()), key=len, reverse=True
        )
        self.said_operator = re.compile(
            rf"(?<![\w.])[A-Za-z]\s+(?:{'|'.join(map(re.escape, operators))})\Z"
        )
        # the signs the English statistics step reads with nothing before them (all but "=")
        self.signs_read_alone = frozenset({key[0] for key in said.signs} - {"=", "\u0338"})
        # the capital words of its names of squared statistics: never an author's name before
        # "(2019)" (#101)
        # a unit's reading after a number: a year bracket after it is content, not a
        # citation, before a second run too ("5 °C (2019)" as "5 degrees Celsius (2019)")
        measured = words_of("units", self.units_tag)
        self.measures = tuple(sorted(measured.measures, key=len, reverse=True))
        ones = "|".join(map(re.escape, sorted(measured.ones, key=len, reverse=True)))
        self.number_end = re.compile(rf"(?:\d|(?<!\w)(?:{ones}))\Z" if ones else r"\d\Z")
        # ... unless that number is a label's or a year: it counts nothing, so a unit word
        # after it is a name, as any other is there ("Tabelle 2 Newton (1687)", #1362)
        self.labels = measured.labels
        self.year_words = YEAR_WORDS if language == "de" else frozenset()
        self.read_words = frozenset(
            word for name in said.squared for word in name.split() if word[0].isupper()
        ) - {"R"}
        self.language = language
        # the brackets of the block last read that may cite or date (#1653): where each
        # opens, its end with a glued page, and whether the rule dates it
        self.spots: dict[int, tuple[int, bool]] = {}
        self._forced: Mapping[int, bool] = {}
        self._block_text = ""
        self._heading = False  # the block last read is a heading (#1281)
        self._whole_heading = False  # ... and holds only brackets, this look only
        self._look_text: str | None = None
        self._origin: Callable[[int], int | None] | None = None
        self._spaced: Set[int] = frozenset()  # of the block last read (`block`)

    def block(
        self,
        text: str,
        links: list[tuple[int, int]] | None = None,
        forced: Mapping[int, bool] | None = None,
        *,
        heading: bool = False,
        spaced: Set[int] = frozenset(),
    ) -> list[_Found]:
        """The edits for one block's text; `links` are the spans the links step removes.
        `forced` says for brackets of `spots`, by where they open, whether each dates (True)
        or cites (False) in place of what the rule says (`_looked`); `heading` says that the
        block is a heading; `spaced` are the positions a second run finds a space before,
        where a lone accent dropped after a letter read as words stood (#2192)."""
        self._heading, self._spaced = heading, spaced
        found = _clear_of_soft_line_ends(text, self._looked(text, links, forced))
        return _arrows_apart(text, self._kept_apart(text, found, links or []))

    def _kept_apart(
        self, text: str, found: list[_Found], links: list[tuple[int, int]]
    ) -> list[_Found]:
        """`found` with a space put in after each square bracket that stays as printed and
        has a number said as a word glued after it: "und [Lee19]1 K" reads as its spaced
        twin, "und [Lee19] ein Kelvin", never "[Lee19]ein Kelvin" (#1283)."""
        if not self.units_read or "[" not in text:
            return found
        taken = _joined(sorted([(start, end) for start, end, *_ in found] + list(links)))
        starts = [start for start, _ in taken]
        extra: list[_Found] = []
        stack = list(brackets(text))
        while stack:
            node = stack.pop()
            stack += node.children
            after = node.close + 1
            if text[node.open] != "[" or not text[after : after + 1].isdigit():
                continue
            at = bisect.bisect_right(starts, node.close) - 1
            if at >= 0 and node.close < taken[at][1]:
                continue  # it goes or is read, with its own space
            if not self._said_as_a_word(text, after):
                continue
            printed = _printed(text[node.open : after])
            reason = f'bracket "{printed}" stays as printed, apart from the number after it'
            extra.append((after, after, EditKind.REPLACE, " ", f"{reason} (TP-04)"))
        return sorted(found + extra) if extra else found

    def _looked(
        self,
        text: str,
        links: list[tuple[int, int]] | None = None,
        forced: Mapping[int, bool] | None = None,
    ) -> list[_Found]:
        """The edits for one block's text; `links` are the spans the links step removes.
        `forced` says for brackets of `spots`, by where they open, whether each dates (True)
        or cites (False) in place of what the rule says; `spots` is the same whatever is
        forced.

        A second run sees the text without this step's removals and the links': "Lee (Smith,
        2019) (2019)" is "Lee (2019)" then, "(Smith, 2019, https://x.org)" is "(Smith, 2019)"
        and "(see (527794))" is "(see)". So the brackets are decided again on that text, look
        after look, until a look changes nothing, however deep the nest; a later look's edit
        takes along the earlier ones inside it (#285; #306, #308, #309, D-577,
        D-588). The looks are bounded by the text's brackets, which no look adds, and all
        looks together read at most a fixed multiple of the text: a nest that needs more stays
        as printed, so no shape costs quadratic time (D-599).
        """
        links = sorted(links or [])
        self.spots, self._forced, self._block_text = {}, forced or {}, text
        roots = brackets(text) if self._heading else []
        shells = (
            self._heading_shell_spans(text, roots)
            if self._heading and self._only_brackets(text, roots)
            else []
        )
        found = (
            self._heading_shells_looked_past(text, shells, links)
            if shells
            else self._once(text, links, ())
        )
        looks = len(_LOOK_BRACKETS.findall(text))
        # the work all looks may do: a fixed multiple of the text, so no shape that needs a
        # look per level costs quadratic time; a nest still unsettled then stays as printed
        # (#330, D-599)
        budget = _LOOK_WORK * (len(text) + _LOOK_BACK)
        gone = [(a, b) for a, b, _, _, why in found if why.startswith(_IDENTIFIER_REASON)]
        if gone:
            # identifiers first, with every other bracket decided anew on the text without
            # them, as before D-577: "(527794) (Müller, 2019) zeigt" keeps "Müller" as the
            # subject (#285); this look comes on top of the others
            found = self._identifiers_looked_past(text, found, gone, links)
        while looks > 0:
            looks -= 1
            removed = _joined(
                sorted([(a, b) for a, b, kind, *_ in found if kind is EditKind.REMOVE] + links)
            )
            if not removed:
                break
            # the text as a second run reads it: removals cut, readings written in
            rewrite = _Rewrite(
                text,
                sorted(
                    [(a, b, "") for a, b in removed]
                    + [(a, b, r) for a, b, kind, r, _ in found if kind is EditKind.REPLACE]
                ),
            )
            if rewrite.text is None:
                break  # a reading overlaps a removal: no look past them
            budget -= len(rewrite.text)
            back: list[_Found] = []
            for start, end, kind, replacement, reason in self._once(
                rewrite.text, [], rewrite.at, lambda at, rewrite=rewrite: rewrite.printed(at, True)
            ):
                first, last = rewrite.printed(start, True), rewrite.printed(end, False)
                if first is None or last is None or first >= last:
                    continue  # inside a reading of the look before: that reading stands
                # a later edit never holds a link's span, which is the links step's own edit
                pieces = _around(links, first, last)
                if (
                    self.links_read
                    and pieces != [(first, last)]
                    and reason.startswith(_LEAD_WORDS_REASON)
                ):
                    # a link that is read stays in the script, so a bracket of lead words
                    # around it points to it, and no lone bracket or full stop of it goes:
                    # "Noise(siehe https://x.org/c)\u200bvgl. https://x.org/d(…)" (#1909)
                    continue
                if kind is EditKind.REPLACE and len(pieces) != 1:
                    continue  # a reading cannot be split; the bracket stays as the look before
                back += [(a, b, kind, replacement, reason) for a, b in pieces]
            later = _merged(found, back)
            if later == found:
                break
            if budget < 0:
                return _unsettled_as_printed(text, found, later)
            found = later
        return found

    def _heading_shells_looked_past(
        self,
        text: str,
        shells: list[tuple[int, int]],
        links: list[tuple[int, int]],
    ) -> list[_Found]:
        """The edits of a citation-only heading once round brackets around numeric citations
        and their lead words are unwrapped (#2152, #2284)."""
        read, cuts = _without(text, shells)
        read_links = [(cuts.read(start), cuts.read(end)) for start, end in links]
        back = [
            (cuts.printed(start, True), cuts.printed(end, False), kind, replacement, reason)
            for start, end, kind, replacement, reason in self._once(
                read, read_links, cuts.at, lambda at: cuts.printed(at, True)
            )
        ]
        starts = [start for start, *_ in back]
        kept: list[_Found] = []
        for start, end in shells:
            at = bisect.bisect_right(starts, start) - 1
            if at < 0 or back[at][1] < end:
                printed = _printed(text[start:end])
                reason = f'heading shell "{printed}" around citations is not read (TP-04)'
                kept.append((start, end, EditKind.REMOVE, "", reason))
        return sorted(kept + back)

    def _heading_shell_spans(self, text: str, roots: list[_Bracket]) -> list[tuple[int, int]]:
        """In a heading made only of citations (#1281), the spans of every round bracket
        around numeric citations (and its lead words), nested or beside other brackets, so
        they count as if not printed (#2284)."""
        spans: list[tuple[int, int]] = []
        for node in roots:
            found = self._numeric_shell(text, node)
            if found is not None:
                spans += found
        return _joined(sorted(spans))

    def _numeric_shell(self, text: str, node: _Bracket) -> list[tuple[int, int]] | None:
        """The opening, inner lead-word, and closing spans to drop for a round bracket holding
        only numeric/key citations (or nested such shells) and optional lead words, or None."""
        if text[node.open] != "(" or not node.children:
            return None
        inner = text[node.open + 1 : node.close]
        if self.numeric_aside.match(inner):
            if any(not self._is_numeric_or_key(text, child) for child in node.children):
                return None
            spans = [(node.open, node.children[0].open)]
            for prev, child in itertools.pairwise(node.children):
                leads = self.leads_before.search(text, prev.close + 1, child.open)
                if leads is not None:
                    spans.append((leads.start(), child.open))
            spans.append((node.children[-1].close + 1, node.close + 1))
            return spans
        # nested round shell(s) around numeric citations ("((see [1]))", "((see [1]) [2])")
        lead = text[node.open + 1 : node.children[0].open]
        if lead.strip() and not self._only_lead_left(lead):
            return None
        if text[node.children[-1].close + 1 : node.close].strip():
            return None
        spans = [(node.open, node.children[0].open)]
        for prev, child in itertools.pairwise(node.children):
            gap = text[prev.close + 1 : child.open]
            leads = self.leads_before.search(text, prev.close + 1, child.open)
            join_gap = text[prev.close + 1 : leads.start()] if leads is not None else gap
            if join_gap.strip() and not self.printed_gap.fullmatch(join_gap):
                return None
            if leads is not None:
                spans.append((leads.start(), child.open))
        has_shell = False
        for child in node.children:
            if text[child.open] == "[":
                if not self._is_numeric_or_key(text, child):
                    return None
            else:
                nested = self._numeric_shell(text, child)
                if nested is None:
                    return None
                has_shell = True
                spans += nested
        if not has_shell:
            return None
        spans.append((node.children[-1].close + 1, node.close + 1))
        return spans

    def _is_numeric_or_key(self, text: str, node: _Bracket) -> bool:
        """True if `node` is a square bracket holding numeric citations or a known key, never
        a German decimal interval (#266)."""
        if text[node.open] != "[" or node.children:
            return False
        inside = text[node.open + 1 : node.close]
        if self._decimal_interval(inside):
            return False
        return _NUMERIC.match(inside) is not None or _keys(inside, self.keys) is not None

    def _identifiers_looked_past(
        self,
        text: str,
        found: list[_Found],
        gone: list[tuple[int, int]],
        links: list[tuple[int, int]],
    ) -> list[_Found]:
        """The edits once the brackets are decided again on the text without the removed
        identifiers; an identifier inside an edit of that look goes with it (#285)."""
        read, cuts = _without(text, gone)
        read_links = [(cuts.read(start), cuts.read(end)) for start, end in links]
        back = [
            (cuts.printed(start, True), cuts.printed(end, False), kind, replacement, reason)
            for start, end, kind, replacement, reason in self._once(
                read, read_links, cuts.at, lambda at: cuts.printed(at, True)
            )
        ]
        starts = [start for start, *_ in back]
        kept = []
        for item in found:
            if not item[4].startswith(_IDENTIFIER_REASON):
                continue
            at = bisect.bisect_right(starts, item[0]) - 1
            if at < 0 or back[at][1] < item[1]:
                kept.append(item)
        return sorted(kept + back)

    def _once(
        self,
        text: str,
        links: list[tuple[int, int]],
        cuts: Sequence[int],
        origin: Callable[[int], int | None] | None = None,
    ) -> list[_Found]:
        """One look at `text`: the block's text, or that text as a later look reads it, where
        `origin` gives a position's place in the block's text."""
        found: list[_Found] = []
        self._look_text, self._origin = text, origin
        self._runs: dict[int, int] = {}  # for `_before_removals`, this look only
        self._paired, self._numbered = set(), set()
        self._link_starts = {end: start for start, end in links}  # for `_numeric`
        self._link_ends = {start: end for start, end in links}  # for `_glued_word`
        self._run_items, self._round_ends = {}, set()
        self._nest_names, self._whole = {}, set()
        roots = brackets(text)
        self._whole_heading = self._heading and self._only_brackets(text, roots)
        self._lists = self._bracket_lists(text, roots)
        produced: dict[int, list[_Found]] = {}
        for node in roots:
            first = len(found)
            self._visit(text, node, found, cuts)
            produced[node.open] = found[first:]
        found = self._runs_of_both_kinds(text, roots, produced)
        found.sort()
        settled = _settled(text, self._unhung(text, _settled(text, found), _pairs(roots)))
        tidied = self._joins_apart(text, _shells(text, self._tidied(text, settled)))
        if self.links_read:
            # a link that is read takes no white space or punctuation from a citation (#1493)
            return tidied
        ended = self._sentence_ends_after_links(text, tidied, links)
        return self._spaces_before_links(text, _clear_of_links(text, ended, links), links)

    def _sentence_ends_after_links(
        self, text: str, found: list[_Found], links: list[tuple[int, int]]
    ) -> list[_Found]:
        """A removal that starts a sentence followed by nothing but the links the links step
        removes takes the sentence's end along: "Done. (Smith, 2019) https://x.org. Then"
        reads "Done. Then", not "Done. . Then" (#1493)."""
        if not links:
            return found
        starts = [start for start, _ in links]
        taken = sorted((start, end) for start, end, *_ in found)
        extra: list[_Found] = []
        for start, end, kind, _, reason in found:
            if kind is not EditKind.REMOVE or not self._starts_sentence(text, start):
                continue
            position, passed = end, False
            while True:
                at = bisect.bisect_right(starts, position) - 1
                if at >= 0 and links[at][0] <= position < links[at][1]:
                    position, passed = links[at][1], True
                elif position < len(text) and text[position].isspace():
                    position += 1
                else:
                    break
            stop = _AFTER_START.match(text, position)
            if not (passed and stop and text[position] in ".!?"):
                continue
            at = bisect.bisect_left(taken, (stop.end(), stop.end()))
            if at == 0 or taken[at - 1][1] <= position:  # no removal of its own holds it
                extra.append((position, stop.end(), EditKind.REMOVE, "", reason))
        return sorted(found + extra) if extra else found

    def _spaces_before_links(
        self, text: str, found: list[_Found], links: list[tuple[int, int]]
    ) -> list[_Found]:
        """A removal that starts where a link's removal ends and stands before punctuation
        takes the white space before that link along: the links step leaves it for a bracket
        glued after the link, which may stay ("Text (see https://x.org)(more)", #371), so a
        citation that goes there would leave it before the full stop: 'is at
        "https://a.org"[3]. Then' reads "is. Then", not "is . Then" (#1301). Before a word
        the space stays, so the text still reads where the link is read after all."""
        if not links:
            return found
        taken = [(start, end) for start, end, *_ in found]
        extra: list[_Found] = []
        for start, end, kind, _, reason in found:
            link_start = self._link_starts.get(start)
            if kind is not EditKind.REMOVE or link_start is None:
                continue
            if text[end : end + 1] not in tuple(".,;:!?)]"):
                continue
            space = link_start
            while space > 0 and text[space - 1].isspace():
                space -= 1
            if 0 < space < link_start and not any(a < link_start and space < b for a, b in taken):
                extra.append((space, link_start, EditKind.REMOVE, "", reason))
        return sorted(found + extra) if extra else found

    def _joins_apart(self, text: str, found: list[_Found]) -> list[_Found]:
        """A removal between two join words takes the one before along: "Then it and (Lee,
        2019) and more" reads "Then it and more", not "Then it and and more"; so does "Then it
        and https://x.org (Lee, 2019) and more", the join word then an edit of its own before
        the link's removal (#628), and "Then it and (Lee, 2019) https://x.org and more", the
        join word after the link (#847). Not where the join word starts the sentence. Where
        the second is an "&" glued to the removal, the white space before the first stays, so
        "it &(Lee, 2019)& more" reads "it & more", not "it& more" (#1286)."""
        result: list[_Found] = []
        kept_end = 0
        for start, end, kind, replacement, reason in found:
            after = self._past_links(end)
            glued = text[after : after + 1] == "&"
            if kind is EditKind.REMOVE and self.join_after.match(text, after):
                before = self._before_links(start, kept_end)
                window = max(kept_end, before - _LOOK_BACK)
                left = self.join_before.search(text, window, before)
                if (
                    left
                    and text[window : left.start()].strip()
                    and not self._starts_sentence(text, left.start(1))
                ):
                    said, _, feature = reason.rpartition(" (")
                    reason = f'{said}; "{left.group(1)}" before it goes too ({feature}'
                    cut = left.start(1) if glued else left.start()
                    if before == start:
                        start = cut
                    else:
                        result.append((cut, before, kind, replacement, reason))
            result.append((start, end, kind, replacement, reason))
            kept_end = end
        return result

    def _unhung(self, text: str, found: list[_Found], pairs: dict[int, int]) -> list[_Found]:
        """Removals that would leave a separator hanging at a bracket's edge take it along:
        "((527794); 2019)" reads "(2019)", "(see (527794) and Lee, 2019)" reads "(see Lee,
        2019)", "(527794, (Smith, 2019))" reads "(527794)" (#305). A removal that would glue
        a full stop, a comma or a digit to a digit after it is not made: ". .(Müller,
        2019)12.345" would read as a decimal on a second run (#308, D-577). `pairs` maps each
        matched bracket's opening to its closing and back: only a bracket around the removal
        has an edge, so "and (see [12]))" keeps its "and"."""
        # removals side by side count as one: "( (Müller, 2019) [12]; [1,2; 3,4])" (#272);
        # where each run of them ends, and the edit after it, worked out once (linear time)
        past, after = [0] * len(found), [0] * len(found)
        for number in reversed(range(len(found))):
            past[number], after[number] = found[number][1], number + 1
            if (
                found[number][2] is EditKind.REMOVE
                and number + 1 < len(found)
                and found[number + 1][2] is EditKind.REMOVE
                and _adjacent(text, found[number][1], found[number + 1][0])
            ):
                past[number], after[number] = past[number + 1], after[number + 1]
        result: list[_Found] = []
        firsts: list[int] = []  # where the run of removals of each kept edit starts
        lasts: list[int] = []  # where the kept text before that run ends
        took: list[bool] = []  # whether that run took a separator after lead words along
        for number, (start, end, kind, replacement, reason) in enumerate(found):
            if kind is EditKind.REMOVE and self._would_glue(text, start, end):
                continue
            if (
                result
                and result[-1][2] is EditKind.REMOVE
                and _adjacent(text, result[-1][1], start)
            ):
                first, last, taken = firsts[-1], lasts[-1], took[-1]
            else:
                first, last, taken = start, result[-1][1] if result else 0, False
            if kind is EditKind.REMOVE:
                following = found[number + 1][0] if number + 1 < len(found) else len(text)
                beyond = found[after[number]][0] if after[number] < len(found) else len(text)
                ahead = self.hung_ahead.match(text, end, following) or self._hung_between(
                    text, found, number, past, after
                )
                lead = ahead and self.lead_before.search(text, max(last, first - _LOOK_BACK), first)
                # past the links that go right after the run: "( und (Müller, 2019),
                # https://x.org)" is "( und, https://x.org)" on a second run, whose links
                # step takes "und" along with the link; so this run takes it (#1959, D-577)
                closing = _CLOSE_AHEAD.match(text, self._past_links(past[number]), beyond)
                # `lead` is only looked for once `ahead` matched
                if ahead and lead and pairs.get(lead.start(), -1) >= past[number]:
                    end = ahead.end()  # "(see (527794) and Lee": " and" goes with it
                    if not text[first].isspace():  # "((527794); 2019)": the space after "; "
                        end += len(text[end:following]) - len(text[end:following].lstrip())
                    taken = True
                elif taken and past[number] == end and not text[first].isspace():
                    # "((Smith, 2019), [3] Lee)" is "(Lee)", as "((Smith, 2019), Lee)" is
                    end += len(text[end:following]) - len(text[end:following].lstrip())
                elif (
                    closing
                    and pairs.get(closing.end() - 1, len(text)) < first
                    and (
                        behind := self.hung_behind.search(
                            text, max(last, start - _LOOK_BACK), start
                        )
                    )
                ):
                    start = behind.start()  # "(527794, (Smith, 2019))": ", " goes with it
            result.append((start, end, kind, replacement, reason))
            firsts.append(first)
            lasts.append(last)
            took.append(taken)
        return result

    def _hung_between(
        self, text: str, found: list[_Found], number: int, past: list[int], after: list[int]
    ) -> re.Match[str] | None:
        """The separator between the removal `found[number]` and the next one, if only it
        stands between them and kept text follows the next one's run: "((Smith, 2019), [3]
        Lee)" leaves "," hanging as "((Smith, 2019), Lee)" does (#1508)."""
        ahead = number + 1
        if ahead >= len(found) or found[ahead][2] is not EditKind.REMOVE:
            return None
        hung = self.hung_between.fullmatch(text, found[number][1], found[ahead][0])
        tail = found[after[ahead]][0] if after[ahead] < len(found) else len(text)
        if hung is None or not text[past[ahead] : tail].strip():
            return None
        kept = text[past[ahead] : tail].lstrip()
        return hung if kept[0] not in ")]" else None

    def _would_glue(self, text: str, start: int, end: int) -> bool:
        """True if removing text[start:end] joins a full stop, comma or digit to a digit after
        it; not the full stop of an abbreviation read in words ("vgl.(527794)2019")."""
        return (
            start > 0
            and text[start - 1] in _GLUES
            and end < len(text)
            and text[end].isdigit()
            and not (text[start - 1] == "." and self._reads_full_stop(text, start))
        )

    def _tidied(self, text: str, found: list[_Found]) -> list[_Found]:
        """Removals that would leave two marks side by side take one along (#66):
        "Smith et al. (2019). Then" reads "Smith et al. Then"; "noise [12], [3]." reads
        "noise."; "x. [12]. [3]." reads "x."."""
        result = list(found)
        kept_end = 0  # end of the text kept before the next edit
        last, last_at, first_after = "", -1, 0  # the last mark heard, where, and the edit after
        before_last, before_at = "", -1  # what was heard before that mark, and where
        for index in range(len(result)):
            start, end, kind, replacement, _reason = result[index]
            mark_at = _last_mark_at(text, kept_end, start)
            if mark_at >= 0:
                heard_from = max(kept_end, mark_at - _LOOK_BACK)
                heard = text[heard_from:mark_at].rstrip()
                before_last = heard[-1] if heard else last
                before_at = heard_from + len(heard) - 1 if heard else last_at
                last, last_at, first_after = text[mark_at], mark_at, index
            after = text[end : end + 1]
            following = result[index + 1][0] if index + 1 < len(result) else len(text) + 1
            if kind is EditKind.REMOVE and last and after and end + 1 <= following:
                if last in ",;:" and after in ".!?" and last_at >= 0:
                    # "noise, [3]." reads "noise."
                    result[first_after] = _starting_at(result[first_after], last_at)
                    # "e.g., [3]." reads "e.g."; "usw., [3]." reads "und so weiter." as the
                    # full stop is read with "usw." and the sentence keeps its own (#2167)
                    if before_last == "." and not (
                        before_at >= 0 and self._reads_full_stop(text, before_at + 1)
                    ):
                        result[index] = _ending_at(result[index], end + 1)
                elif (
                    ((last in ".!?" and after in ".,;:") or (last in ",;" and after in ",;"))
                    and not (after != "." and self._abbreviation_before(text, kept_end, start))
                    # "Kap." is read "Kapitel", its full stop with it: the sentence keeps its
                    # own ("Siehe Kap. (Müller, 2019). Dann", #227)
                    and not (
                        last == "." and last_at >= 0 and self._reads_full_stop(text, last_at + 1)
                    )
                ):
                    # "et al. (2019). Then" reads "et al. Then"
                    result[index] = _ending_at(result[index], end + 1)
            kept_end = result[index][1]
            if kind is EditKind.REPLACE:
                last, last_at = replacement[-1:] or last, -1
        return result

    def _abbreviation_before(self, text: str, kept_end: int, start: int) -> bool:
        """True if the kept text before `start` ends with an abbreviation ("et al.")."""
        words = text[max(kept_end, start - _LOOK_BACK) : start].split()
        return bool(words) and words[-1].lstrip("([").lower() in self.abbreviations

    def _visit(self, text: str, root: _Bracket, found: list[_Found], cuts: Sequence[int]) -> None:
        """Decide a bracket, then the inner brackets of what stays; no recursion, so a deep
        nest of brackets cannot overflow the stack."""
        # every bracket decided once, inner ones first, so an outer bracket can be judged on
        # what its inner brackets read (#271); a loop, not recursion, for deep nests
        order, stack = [], [root]
        while stack:
            node = stack.pop()
            order.append(node)
            stack += node.children
        decided: dict[int, list[_Found] | None] = {}
        for node in reversed(order):
            decided[node.open] = self._decide(text, node, decided, cuts, found)
        pending: list[_Bracket | list[_Found]] = [root]
        while pending:
            node = pending.pop()
            if isinstance(node, list):  # the edits of a run of inner brackets
                found += node
                continue
            handled = decided[node.open]
            if handled is None:
                pending += reversed(self._inner_runs(text, node.children))
                continue
            found += handled
            if node.open in self._whole:
                continue  # its edits hold every inner bracket's (#626)
            pending += reversed(
                [  # inner brackets of kept text are still looked at, unless this bracket's
                    # edits already hold theirs (a nest that keeps an inner citation's names)
                    child
                    for child in node.children
                    if not any(
                        start <= child.open and child.close < end for start, end, *_ in handled
                    )
                    and not _covered(decided[child.open], handled)
                ]
            )

    def _decide(
        self,
        text: str,
        node: _Bracket,
        decided: dict[int, list[_Found] | None],
        cuts: Sequence[int] = (),
        found: Sequence[_Found] = (),
    ) -> list[_Found] | None:
        nest = self._nest(text, node, decided)
        if nest is not None:
            # every item a citation: the nest is decided by its parts, not by its flat form,
            # which the step may not parse ("((Smith, 2019) / (Lee, 2018))", #626 ruling)
            names, joins = nest
            self._nest_names[node.open] = nest
            self._whole.add(node.open)
            end = self._glued_page(text, node.close + 1)
            subject = self._is_subject(text, node.open, end)
            if subject or self._noun_at(text, node.open):
                role = "is the subject of the sentence" if subject else "is part of the sentence"
                return self._subject(text, node, names, end, role, self._joins_said(joins))
            only = node.children[0]
            # a bracket around one citation is named as before #415: "Text ( (Smith, 2019))"
            lead_only = len(node.children) == 1 and self._only_lead_left(
                text[node.open + 1 : only.open] + text[only.close + 1 : node.close]
            )
            what = _LEAD_WORDS_REASON if lead_only else "citation"
            return [self._removed(text, node.open, end, what)]
        decision = self._decided(text, node, decided, cuts, found)
        if decision is None and self._citation_left_hanging(text, node, decided):
            # "(Jones, 2020: (Smith, 2019))" would read "(Jones, 2020:)": its flat form stays
            # as printed, and so does the nest, so no citation is half read (#626)
            self._whole.add(node.open)
            return []
        return decision

    def _nest(
        self, text: str, node: _Bracket, decided: dict[int, list[_Found] | None]
    ) -> tuple[list[tuple[int, int]], list[str]] | None:
        """The names of a round bracket with inner brackets whose items are all citations,
        in printed order, and the join before each later name (`_NestScan.join`); None if it
        is no such nest. An item is an inner round bracket that is a citation as a whole (one
        without brackets of its own whose parts are all citations, or a nest) or a part of
        the bracket's own text that is a citation ("(see (Smith, 2019); Jones, 2020)"); lead
        words may open the bracket, and ";", ",", "&", "/" (read "and", D-815), "and" or "or"
        set the items apart, white space alone two inner brackets ("((Smith, 2019) (Lee,
        2018))", #415). Only the bracket's own text is read and each inner bracket's names
        are worked out once, at most `_NEST_NAMES` of them, so a deep nest costs linear time
        (D-599)."""
        children = node.children
        if not children or text[node.open] != "(":
            return None
        names: list[tuple[int, int]] = []
        joins: list[str] = []
        state = _NestScan()
        for number in range(len(children) + 1):
            start = node.open + 1 if number == 0 else children[number - 1].close + 1
            end = children[number].open if number < len(children) else node.close
            if number == 0:
                lead = self.nest_lead.match(text, start, end)
                start = lead.end() if lead else start
            if not self._nest_gap(text, start, end, state, names, joins):
                return None
            if number == len(children):
                break
            child = children[number]
            item = self._item_names(text, child, decided)
            if item is None or not state.item(joins, child=True):
                return None
            names += item[0]
            joins += item[1]
            if len(names) > _NEST_NAMES:
                return None
        if state.join or not names:
            return None
        return names, joins

    def _joins_said(self, joins: list[str]) -> list[str]:
        """How a nest's names are joined: as a list ("A, B and C"), or with "or" before the
        last name where only "or" joins it (#622); where "and" and "or" both do, each join
        word where it is printed and a comma elsewhere, as #1255 reads such a numeric run, and
        so where "and/or" or a word read as printed ("sowie", #1429) does."""
        said = {",": self.wording.list_comma, "and": self.wording.list_and}
        said["or"] = f" {self.words.or_word} "
        said["and/or"] = f" {self.words.and_word}/{self.words.or_word} "
        printed = any(join not in said for join in joins)
        if ("or" in joins and "and" in joins) or "and/or" in joins or printed:
            return [said.get(join, f" {join} ") for join in joins]
        last = said["or"] if "or" in joins else said["and"]
        return [said[","]] * (len(joins) - 1) + [last] if joins else []

    def _nest_gap(
        self,
        text: str,
        start: int,
        end: int,
        state: _NestScan,
        names: list[tuple[int, int]],
        joins: list[str],
    ) -> bool:
        """Read one stretch of a nest's own text into `state`, its citation parts' names into
        `names`; False if it holds anything but joins and citation parts."""
        cursor = start
        for join in itertools.chain(self.nest_join.finditer(text, start, end), [None]):
            stop = join.start() if join else end
            if not self._nest_piece(text, cursor, stop, state, names, joins):
                return False
            if join is None:
                break
            if not state.items:
                return False  # a join before any item: "(and (Smith, 2019))"
            word = (join["word"] or "").lower()
            if join["both"]:
                state.joined("and/or")  # "(Smith, 2019) and/or (Lee, 2018)": as printed
            elif word == self.words.or_word:
                state.joined("or")
            elif join["also"]:
                state.joined(join["also"])  # "(Müller, 2019) sowie (Lee, 2018)": as printed
            else:
                state.joined("and" if word or join["mark"] else ",")
            cursor = join.end()
        return True

    def _nest_piece(
        self,
        text: str,
        start: int,
        end: int,
        state: _NestScan,
        names: list[tuple[int, int]],
        joins: list[str],
    ) -> bool:
        """One piece of a nest's own text between joins: empty, or a citation part, a comma
        before or after it setting it off from an inner bracket."""
        piece = text[start:end]
        core = piece.strip()
        if core.startswith(","):
            if not state.items:
                return False
            state.joined(",")
            core = core[1:].strip()
        trailing = core.endswith(",")
        core = core.rstrip(",").strip()
        if core:
            first = start + piece.index(core)
            part = (first, first + len(core))
            if len(core) > _LOOK_BACK or not self._is_citation(text, part):
                return False
            if not state.item(joins, child=False):
                return False
            names.append(self._part_authors(text, part))
            if len(names) > _NEST_NAMES:
                return False
        if trailing:
            if not state.items:
                return False
            state.joined(",")
        return True

    def _item_names(
        self, text: str, child: _Bracket, decided: dict[int, list[_Found] | None]
    ) -> tuple[list[tuple[int, int]], list[str]] | None:
        """The names of an inner bracket that is a citation as a whole and the joins between
        them, or None."""
        nest = self._nest_names.get(child.open)
        if nest is not None:
            return nest
        if child.children or text[child.open] != "(" or not decided.get(child.open):
            return None
        parts = self._parts(text, child)
        named = self._named(text, parts)
        if not parts or not self._all_same_or_named(text, parts, named):
            return None
        return [self._part_authors(text, part) for part in named], [","] * (len(named) - 1)

    def _citation_left_hanging(
        self, text: str, node: _Bracket, decided: dict[int, list[_Found] | None]
    ) -> bool:
        """True if a bracket that is no citation has inner brackets that are all citations
        and a citation part in its own text that a mark no join is sets off from them, a
        colon or a dash: "(Jones, 2020: (Smith, 2019))". Only its own text is read
        (D-599)."""
        if not node.children or text[node.open] != "(" or len(node.children) > _NEST_NAMES:
            return False
        if any(self._item_names(text, child, decided) is None for child in node.children):
            return False
        bounds = [node.open, *(i for child in node.children for i in (child.open, child.close))]
        bounds.append(node.close)
        for start, end in itertools.batched(bounds, 2):
            if end - start > _LOOK_BACK:
                continue
            for piece in text[start + 1 : end].split(";"):
                core = piece.strip(" \t\n,;:.-–—/&")
                if not core or not _HANGING_MARK.search(piece.replace(core, " ")):
                    continue  # set off by joins only: the looks after decide it, as before
                at = text.find(core, start + 1, end)
                if self._is_citation(text, (at, at + len(core))):
                    return True
        return False

    def _decided(
        self,
        text: str,
        node: _Bracket,
        decided: dict[int, list[_Found] | None],
        cuts: Sequence[int] = (),
        found: Sequence[_Found] = (),
    ) -> list[_Found] | None:
        if node.close - node.open - 1 > _MAX_BRACKET:
            # too long to parse, unless it is short once its inner brackets' edits are made:
            # a nest of any depth is decided inner first (D-588)
            return self._cited_once_inner_citations_go(text, node, decided)
        inside = text[node.open + 1 : node.close]
        if text[node.open] == "[":
            author_year = self._square_author_year(text, node, inside)
            if author_year is not None:
                return author_year
            return self._numeric(
                text, node, inside, _before_removals(text, node.open, found, self._runs)
            )
        if (
            self.editions
            and not node.children
            and page_reference(inside)
            and _bare(text, node.open, self.language)
        ):
            # "(153/150)", "(1998, 195; 2019, 150)": the pages of a passage in two editions,
            # in a document that cites two editions (D-812); without that a pair stays
            return [self._removed(text, node.open, node.close + 1, "page reference")]
        if self._identifiers_only(text, node, decided) and not _NAMES_ITS_NUMBER[
            self.language
        ].search(_before(text, node.open)):
            # "(0801700)", "(grant no. DMS-1912345)": a grant or award number, no quantity
            # (#285, D-547); the script and the read-along keep it as printed
            printed = _printed(text[node.open : node.close + 1])
            reason = (
                f'{_IDENTIFIER_REASON} "{printed}", such as a grant number, is not read (TP-03)'
            )
            start, end = self._with_space(text, node.open, node.close + 1)
            return [(start, end, EditKind.REMOVE, "", reason)]
        if (_cut_inside(cuts, node) and self._only_lead_left(inside)) or self._lead_around_gone(
            text, node, decided
        ):
            # "((Smith, 2019); (Lee, 2018)) is cited" names them all, as the flat form does
            # (#372, D-668); a list of names is the only reading here that replaces anything
            nest = self._cited_once_inner_citations_go(text, node, decided) or []
            if any(kind is EditKind.REPLACE for _, _, kind, *_ in nest) or _keeps_text(nest, node):
                # ... and so does one: "((Smith, 2019)) is cited" reads "Smith" (#415, D-791)
                return nest
            # "(see (527794))" without its identifier is "(see)": a pointer to nothing
            return [self._removed(text, node.open, node.close + 1, _LEAD_WORDS_REASON)]
        if self.numeric_aside.match(inside):
            if any(
                self._decimal_interval(inner)
                or (_KEYS.match(inner) is not None and _keys(inner, self.keys) is None)
                for inner in _SQUARE.findall(inside)
            ):
                # "([1,2; 3,4])": an interval stays on its own, so the aside does too and each
                # inner bracket is judged alone ("([12]; [1,2; 3,4])" keeps the interval); a
                # second run, after "(Müller, 2019) [1,2; 3,4]" lost its citation, decides the
                # same (#266, D-534)
                return None
            return [self._removed(text, node.open, node.close + 1, "citation")]
        if (
            self._years_only(inside)
            and _no_period(inside)
            and (
                names := self._names_before(
                    text, _before_removals(text, node.open, found, self._runs)
                )
            )
        ):
            end = self._glued_page(text, node.close + 1)
            printed = _printed(f"{names} {text[node.open : end]}")
            reason = f'year of the citation "{printed}" is not read; the names stay (TP-04)'
            start, end = self._with_space(text, node.open, end)
            return [(start, end, EditKind.REMOVE, "", reason)]
        if self.editions and not node.children and _bare(text, node.open, self.language):
            editions = self._edition_citation(text, node, inside, found)
            if editions is not None:
                return editions
        if _FULL_STOP_INSIDE.search(inside) and not self._starts_sentence(text, node.open):
            return None  # "It holds (Smith, 2019.)": its full stop ends the sentence outside
        parts = self._parts(text, node)
        named = self._named(text, parts)
        cited = self._cited(text, parts or [], named)
        if not cited or not all(cited):
            whole = self._cited_once_inner_citations_go(text, node, decided)
            if whole is not None:
                return whole
        if parts is None:
            return None
        if not any(cited):
            return None
        if all(cited):
            return self._all_cited(text, node, named)
        mixed = self._mixed(text, node, parts, cited)
        if named and not node.children:
            # its citation is an aside to the short form, and so are the citation brackets
            # joined to it, as if printed in this one bracket: at its end (#2016), first or
            # in the middle, and before it (#2141)
            names = tuple(self._part_authors(text, part) for part in named)
            item = _RunItem(node.open, node.close + 1, False, names=names, kept=tuple(mixed))
            self._run_items[node.open] = item
        return mixed

    def _edition_citation(
        self, text: str, node: _Bracket, inside: str, found: Sequence[_Found]
    ) -> list[_Found] | None:
        """A bracket made only of the parts of a citation of two editions goes whole, in a
        document that cites two editions: "Heydorn (1988/2019, 153/150)" reads "Heydorn",
        "(1998, 195–197; 2019, 150)" and "(1998/2019; Smith 2001)" go (#1414). None for any
        other bracket."""
        offset = node.open + 1

        def named(start: int, end: int) -> bool:
            return self._is_citation(text, (offset + start, offset + end))

        parts = _edition_parts(inside, self.language, named)
        if parts is None:
            return None
        names = self._names_before(text, _before_removals(text, node.open, found, self._runs))
        if not _edition_cites(parts, bool(names)):
            return None
        if names:
            end = self._glued_page(text, node.close + 1)
            printed = _printed(f"{names} {text[node.open : end]}")
            reason = f'year of the citation "{printed}" is not read; the names stay (TP-04)'
            start, end = self._with_space(text, node.open, end)
            return [(start, end, EditKind.REMOVE, "", reason)]
        named_parts = [
            (offset + part.head[0], offset + part.head[1]) for part in parts if part.named
        ]
        if named_parts:
            return self._all_cited(text, node, named_parts)
        return [self._removed(text, node.open, node.close + 1, "page reference")]

    def _square_author_year(self, text: str, node: _Bracket, inside: str) -> list[_Found] | None:
        """A square bracket whose every part is an author-year citation, decided as a round
        one is ("[Smith et al. 2019]", ACM's style); None for any other square bracket, which
        the numeric rules judge. Only one without inner brackets, and only whole: a square
        bracket that also holds other text stays as printed (#1307)."""
        if node.children or (
            _FULL_STOP_INSIDE.search(inside) and not self._starts_sentence(text, node.open)
        ):
            return None
        parts = self._parts(text, node)
        named = self._named(text, parts)
        if not parts or not named or not all(self._cited(text, parts, named)):
            return None
        return self._all_cited(text, node, named)

    def _all_cited(self, text: str, node: _Bracket, named: list[tuple[int, int]]) -> list[_Found]:
        """The edits of a bracket whose every part is a citation: its names stay where the
        sentence needs them, else it goes."""
        end = self._glued_page(text, node.close + 1)
        names = [self._part_authors(text, part) for part in named]
        subject = self._is_subject(text, node.open, end)
        noun = self._noun_at(text, node.open)
        if not node.children:
            self._run_items[node.open] = _RunItem(
                node.open, end, subject or noun, names=tuple(names)
            )
            self._round_ends.add(end)
        if subject:
            return self._subject(text, node, names, end, "is the subject of the sentence")
        if noun:
            return self._subject(text, node, names, end, "is part of the sentence")
        return [self._removed(text, node.open, end, "citation")]

    def _years_only(self, inside: str) -> bool:
        """True if a bracket holds only years, as a narrative citation's bracket does."""
        return bool(self.years_only.match(inside) or self.joined_years.match(inside))

    def _identifiers_only(
        self, text: str, node: _Bracket, decided: dict[int, list[_Found] | None]
    ) -> bool:
        """True if a bracket holds only identifiers, as read once its inner brackets' edits
        are made: "(527794 (Smith, 2019))" is "(527794)" then, which a second run removes
        (#285). A bracket with inner brackets is read only if its own text,
        outside them, has a run of five digits, so a deep nest costs no more than before
        (#313)."""
        if not node.children:
            return bool(self.identifiers.match(text, node.open + 1, node.close))
        own = text[node.open + 1 : node.children[0].open] + "".join(
            text[before.close + 1 : after.open]
            for before, after in itertools.pairwise([*node.children, _Bracket(node.close, 0)])
        )
        return bool(_FIVE_DIGITS.search(own)) and bool(
            self.identifiers.match(self._read_inside(text, node, decided))
        )

    def _lead_around_gone(
        self, text: str, node: _Bracket, decided: dict[int, list[_Found] | None]
    ) -> bool:
        """True if a bracket holds only lead words besides inner brackets that go whole:
        "(see (see (527794)))" is "(see)" once the inner ones go, which a second run removes;
        judged inner first, so a nest of them goes in one look (#305, D-577). Only the
        bracket's own text is read, so a deep nest costs linear time (#313)."""
        if not node.children:
            return False
        own = text[node.open + 1 : node.children[0].open] + "".join(
            text[before.close + 1 : after.open]
            for before, after in itertools.pairwise([*node.children, _Bracket(node.close, 0)])
        )
        if len(own) > _LOOK_BACK or not self._only_lead_left(own):
            return False
        return all(
            any(
                kind is EditKind.REMOVE and start <= child.open and child.close < end
                for start, end, kind, *_ in decided.get(child.open) or ()
            )
            for child in node.children
        )

    @staticmethod
    def _read_inside(text: str, node: _Bracket, decided: dict[int, list[_Found] | None]) -> str:
        """A bracket's inside as read once its inner brackets' edits are made, each reading
        written into its own span; "" if an inner bracket stays or an edit does not fit."""
        inside = list(text[node.open + 1 : node.close])
        for child in node.children:
            edits = decided.get(child.open)
            if not edits:
                return ""
            for start, end, _kind, replacement, _reason in edits:
                if start <= node.open or end > node.close or len(replacement) > end - start:
                    return ""
                inside[start - node.open - 1 : end - node.open - 1] = replacement.ljust(end - start)
        return "".join(inside)

    def _cited(
        self, text: str, parts: list[tuple[int, int]], named: list[tuple[int, int]]
    ) -> list[bool]:
        """Which parts go as citations: those `named` and the years after them, and next to
        them identifiers ("(Smith, 2019; 527794)"), as a second run, seeing "(527794)", would
        remove those (#285)."""
        cited = set(named) | self._same_authors(text, parts, named)
        return [
            part in cited or (bool(cited) and bool(self.identifiers.match(text, *part)))
            for part in parts
        ]

    def _all_same_or_named(
        self, text: str, parts: Sequence[tuple[int, int]], named: Sequence[tuple[int, int]]
    ) -> bool:
        """True if every part is a citation part or years of the same authors after one, so
        the bracket is a citation as a whole that names `named` (#2046)."""
        return bool(named) and len(named) + len(self._same_authors(text, parts, named)) == len(
            parts
        )

    def _same_authors(
        self, text: str, parts: Sequence[tuple[int, int]], named: Sequence[tuple[int, int]]
    ) -> set[tuple[int, int]]:
        """The parts of years only right after a citation part, or after such a part: further
        works of the same authors, cited as "," would cite them ("(Smith, 2019; 2021)" is
        "(Smith, 2019, 2021)"); a part of years after any other part ("(RNNGs; 2021)") is
        none (#2046)."""
        same: set[tuple[int, int]] = set()
        citing = set(named)
        for before, part in itertools.pairwise(parts):
            piece = text[part[0] : part[1]]
            if (before in citing or before in same) and (
                self.years_only.match(piece) and _no_period(piece)
            ):
                same.add(part)
        return same

    def _only_lead_left(self, inside: str) -> bool:
        """True if a bracket's inside is only lead words ("see", "e.g.,", "vgl.") and
        punctuation, or nothing."""
        words = _PUNCTUATION_ONLY.sub(" ", inside.lower()).split()
        return " ".join(words) in self.lead_only

    def _cited_once_inner_citations_go(
        self, text: str, node: _Bracket, decided: dict[int, list[_Found] | None]
    ) -> list[_Found] | None:
        """The bracket as one citation if it is one as a second run sees it, once the
        citations in its own inner brackets, round or square, are read: "((Müller, 2019)
        Schmidt, 2020)" is "( Schmidt, 2020)" then, and "(vgl. (Müller, 2019) Schmidt, 2020)"
        is "(vgl. Müller Schmidt, 2020)", so both runs remove it whole; a bracket left empty
        ("((Müller, 2019))") goes too (#271). A separator that an inner removal leaves at the
        bracket's edge, or after its lead words, goes with it as the #305 rule takes it along:
        "((Smith, 2019), Lee, 2020)" is "(Lee, 2020)", so a nest of any depth is decided inner
        first in one look (D-588)."""
        inner = node.children
        if not inner:
            return None
        edits = sorted(edit for child in inner for edit in decided.get(child.open) or ())
        starts = [start for start, *_ in edits]
        years = self._years_after_inner_names(text, inner, decided, edits, starts)
        for child in inner:
            at = bisect.bisect_right(starts, child.open) - 1
            if child.open in years:
                continue  # read as printed, after the names: "(see Smith (2019))"
            if not decided.get(child.open) and not (at >= 0 and child.close < edits[at][1]):
                # an inner bracket that stays as printed: no citation around it; one inside a
                # sibling's edit ("(Smith, 2019)[p. 4]") goes with that sibling
                return None
        read = _Read.of(text, node, edits)
        if read is None:
            return None  # an inner edit before the look-back, or the nest is too long
        end = self._glued_page(text, node.close + 1)
        subject = self._is_subject(text, node.open, end)
        role = "is the subject of the sentence" if subject else "is part of the sentence"
        if (subject or self._noun_at(text, node.open)) and (self._only_items(text, node)):
            # a bracket of inner citations only, besides lead words, separators and a year
            # shell's year, names every one of them, as the flat form does: "((Smith, 2019)
            # (Lee, 2018)) is cited", "(see (Smith, 2019); (Lee, 2018)) is cited" and
            # "((Smith, 2019) 2021) is cited" (#415, D-791; "((Smith, 2019)) is cited" read
            # "is cited." before, D-605)
            listed = self._listed_inner_names(text, node, decided, any_decided=True)
            if len(listed) == len(inner):
                names = sorted(name for _, child_names in listed for name in child_names)
                taken = {edit for child, _ in listed for edit in decided.get(child.open) or ()}
                kept = [edit for edit in edits if edit not in taken]
                return self._with_inner(self._subject(text, node, names, end, role), kept)
        self._separators_left(text, node, read)
        names = None
        rest = read.text[read.open + 1 : read.close]
        if rest.strip() and not (self._year_shell(text, node) and _YEAR_ONLY.fullmatch(rest)):
            local = _Bracket(read.open, read.close)
            parts = self._parts(read.text, local)
            named = self._named(read.text, parts)
            if not parts or not all(self._cited(read.text, parts, named)):
                return None
            names = [
                (read.printed(start), read.printed(end - 1) + 1)
                for start, end in (self._part_authors(read.text, part) for part in named)
            ]
        if subject or self._noun_at(text, node.open):
            # "((Smith, 2019) Jones, 2020) is cited" reads "Jones is cited" on both runs; an
            # inner citation listed with the others keeps its names, as in the flat form:
            # "((Smith, 2019); Jones, 2020) is cited" reads "Smith and Jones" (#278, D-605),
            # and so does every inner citation of the list: "((Smith, 2019); (Lee, 2018))
            # is cited" reads "Smith and Lee" (#372, D-668)
            listed = self._listed_inner_names(text, node, decided, any_decided=False)
            if names is None and len(listed) < len(node.children):
                return None  # "((Smith, 2019)) is cited": nothing left to name, as before
            if listed:
                names = sorted(
                    [name for _, child_names in listed for name in child_names] + (names or [])
                )
                # the listed brackets' own removals give way to the names' edits
                taken = {edit for child, _ in listed for edit in decided.get(child.open) or ()}
                edits = [edit for edit in edits if edit not in taken]
            # it has inner brackets, so without names of its own it returned or took theirs
            assert names is not None  # noqa: S101
            return self._with_inner(self._subject(text, node, names, end, role), edits)
        return [self._removed(text, node.open, end, "citation")]

    def _listed_inner_names(
        self,
        text: str,
        node: _Bracket,
        decided: dict[int, list[_Found] | None],
        *,
        any_decided: bool,
    ) -> list[tuple[_Bracket, list[tuple[int, int]]]]:
        """The inner brackets that are items of the bracket's list and are citations as a
        whole, each with its names' spans: "((Smith, 2019); (Lee, 2018); Jones, 2020)" lists
        the two first ones, "(Jones, 2020; (Smith, 2019))" the last one (#278, #372). An item
        is set off on each side by ";" or "," (maybe with a join word after it: "; and"), by
        the bracket's edge or by white space before another item ("((Smith, 2019) (Lee,
        2018))"), and the first item maybe by lead words ("(see (Smith, 2019); (Lee, 2018))",
        #415, D-791); any other inner bracket ("((Smith, 2019) Jones, 2020)") is not listed
        and reads as before. In a year shell the year counts as the edge (#375).

        Beside parts of its own (`any_decided` false) an item is one removed whole: one read
        with its names stays in the rest, whose parts name it already ("(see (Smith, 2019;
        Lee, 2020), Jones, 2020)" is "(see Smith and Lee, Jones, 2020)" then; #621).
        Of a bracket of items only, any decided inner citation is one (#415)."""
        listed = []
        bounds = [node.open, *(i for child in node.children for i in (child.open, child.close))]
        bounds.append(node.children[-1].close + 1 if self._year_shell(text, node) else node.close)
        for number, child in enumerate(node.children):
            before = text[bounds[2 * number] + 1 : child.open]
            after = text[child.close + 1 : bounds[2 * number + 3]]
            ahead = self.item_after.match(after) is not None or not after.strip()
            # or the bracket's edge, or lead words: before the first item ("(see (Smith, 2019);
            # (Lee, 2018))"); before a later one they make no list, as the rest's parts then
            # hold "see"
            behind = self.item_before.search(before) is not None or self._only_lead_left(before)
            if not (ahead and behind):
                continue
            # an item holds no bracket: parsing one that does reads the nest below it, at
            # every level of a deep nest (quadratic, Windows CI on #621)
            handled = decided.get(child.open)
            if child.children or not handled:
                continue
            if not any_decided and (len(handled) != 1 or handled[0][2] is not EditKind.REMOVE):
                continue
            parts = self._parts(text, child)
            named = [part for part in parts or () if self._is_citation(text, part)]
            if not parts or not self._all_same_or_named(text, parts, named):
                continue
            listed.append((child, [self._part_authors(text, part) for part in named]))
        return listed

    @staticmethod
    def _year_shell(text: str, node: _Bracket) -> bool:
        """True if the bracket is a year shell around inner brackets: "((Smith, 2019); (Lee,
        2020) 2021)" is "( 2021)" once they go, so it goes with them; as the subject, it names
        them all (#375, D-668), and so it does around one: "((Smith, 2019) 2021) is cited"
        reads "Smith is cited" (#415, D-791). As an aside, one inner bracket in a year shell
        goes whole, as in `_shells` (#339)."""
        if not node.children:
            return False
        return _SHELL_YEAR.fullmatch(text, node.children[-1].close + 1, node.close + 1) is not None

    def _only_items(self, text: str, node: _Bracket) -> bool:
        """True if a bracket's own text, outside its inner brackets, is only lead words at its
        start, separators between them ("; and"), and a year shell's year at its end (#415).
        Only the bracket's own text is read, which no other bracket's look reads, so a deep
        nest costs linear time (#313, D-599)."""
        if not node.children:
            return False
        last = node.close
        if self._year_shell(text, node):
            last = node.children[-1].close + 1
        gaps = [text[node.open + 1 : node.children[0].open]] + [
            text[before.close + 1 : after.open]
            for before, after in itertools.pairwise(node.children)
        ]
        gaps.append(text[node.children[-1].close + 1 : last])
        if gaps[0].strip() and not self._only_lead_left(gaps[0]):
            return False
        return all(
            not gap.strip() or self.item_separator.fullmatch(gap) is not None for gap in gaps[1:]
        )

    def _years_after_inner_names(
        self,
        text: str,
        inner: list[_Bracket],
        decided: dict[int, list[_Found] | None],
        edits: list[_Found],
        starts: list[int],
    ) -> set[int]:
        """The inner brackets of years that follow a name once the inner edits before them are
        made: "(see (Smith, 2019) (2019))" is "(see Smith (2019))" then, which a second run
        decides as one citation; read so in this look, a nest of them is decided inner first
        (#330, D-599). `edits` are sorted and apart, `starts` theirs; only the
        look-back before each bracket is read."""
        years = set()
        for child in inner:
            if decided.get(child.open) or not self._years_only(text[child.open + 1 : child.close]):
                continue
            last = bisect.bisect_left(starts, child.open)
            if not last or edits[last - 1][1] > child.open:
                continue  # no inner edit before it, or one around it
            # the look-back as a second run reads it, gathered back from the bracket across
            # the edits before it; a few edits at most, so each bracket costs constant time
            pieces, right, size = [], child.open, 0
            for start, end, _kind, replacement, _reason in reversed(
                edits[max(0, last - _EDITS_LOOKED_BACK) : last]
            ):
                kept = text[max(end, right - _LOOK_BACK + size) : right]
                pieces += [kept, replacement]
                size += len(kept) + len(replacement)
                right = start
                if size >= _LOOK_BACK:
                    break
            else:
                pieces.append(text[max(0, right - _LOOK_BACK + size) : right])
            read = "".join(reversed(pieces))[-_LOOK_BACK:]
            if self._names_before(read, len(read)):
                years.add(child.open)
        return years

    def _separators_left(self, text: str, node: _Bracket, read: _Read) -> None:
        """Blank, in `read`, a separator that an inner removal leaves hanging at the bracket's
        start, after its lead words, or at its end (D-588): "((Smith, 2019), Lee, 2020)" and
        "(Lee, 2020; (Smith, 2019))" are "(Lee, 2020)" then; so does a run of such removals
        (#372)."""
        removed = read.removals
        if not removed:
            return
        last = node.close  # after the last printed character inside
        while last > node.open + 1 and text[last - 1].isspace():
            last -= 1
        for number, (start, _end, at) in enumerate(removed):
            if start <= node.open + 1 or self.lead_before.fullmatch(text, node.open, start):
                # a run of removals set off by separators leaves each of them hanging:
                # "((Smith, 2019); (Lee, 2018); Jones, 2020)" is "(Jones, 2020)" (#372)
                for _start, _end, next_at in removed[number + 1 :]:
                    hung = self.hung_ahead.match(read.text, at + 1, read.close)
                    if not hung or read.text[hung.end() : next_at].strip():
                        break
                    read.blank(hung.start(), hung.end())
                    at = next_at
                if hung := self.hung_ahead.match(read.text, at + 1, read.close):
                    read.blank(hung.start(), hung.end())
                break
        space = re.compile(r"\s*").match(read.text, read.open + 1)
        assert space is not None  # noqa: S101 (\s* matches at any position)
        kept = space.end()  # the first kept item
        for _start, _end, at in removed:
            # one between two items: "(Jones, 2020; (Smith, 2019); Kim, 2017)" is "(Jones,
            # 2020; Kim, 2017)" then (#372); each look reads only the few characters around
            behind = self.hung_behind.search(read.text, max(read.open + 1, at - _HUNG), at)
            ahead = self.hung_ahead.match(read.text, at + 1, read.close)
            if behind and ahead and kept < behind.start():
                read.blank(ahead.start(), ahead.end())
        for number in range(len(removed) - 1, -1, -1):
            start, end, at = removed[number]
            if start < last <= end:
                for _start, _end, previous_at in reversed(removed[:number]):
                    hung = self.hung_behind.search(read.text, max(read.open + 1, at - _HUNG), at)
                    if not hung or read.text[previous_at + 1 : hung.start()].strip():
                        break
                    read.blank(hung.start(), hung.end())
                    at = previous_at
                if hung := self.hung_behind.search(read.text, read.open + 1, at):
                    read.blank(hung.start(), hung.end())
                break

    @staticmethod
    def _with_inner(outer: list[_Found], inner: list[_Found]) -> list[_Found] | None:
        """A nest's own edits and those of its inner brackets that stay in its kept names:
        "(see (Smith, 2019) and Lee, 2020) found it" keeps "Smith" of the inner bracket, so
        its ", 2019)" goes with the outer edits; an inner edit inside an outer one goes with
        it. None if two cross, so the nest stays as before (#279)."""
        kept = []
        for edit in inner:
            if any(start <= edit[0] and edit[1] <= end for start, end, *_ in outer):
                continue
            if any(edit[0] < end and start < edit[1] for start, end, *_ in outer):
                return None
            kept.append(edit)
        return sorted(outer + kept)

    # numeric citations

    def _numeric(
        self, text: str, node: _Bracket, inside: str, at: int | None = None
    ) -> list[_Found] | None:
        """A square bracket of numbers; `at` is where it stands once the brackets before it
        that this look removes are gone ("(Smith, 2019)[12][12] it" is "[12] it" then, which
        a second run reads as the subject, #308, D-577)."""
        at = node.open if at is None else at
        # after removals that start with a space it stands where they stood, after that
        # space: "Lee (Smith, 2019)[12]" judges "[12]" as "Lee [12]" (#338, D-605)
        # ... and so it does after a removed link's bracket: "Text (see https://x.org)[12]"
        edge = at
        if at == node.open:
            kept = len(text[:at].rstrip())
            edge = self._link_starts.get(kept, self._link_starts.get(at, at))
        glued = (
            "" if edge < node.open and text[edge : edge + 1].isspace() else text[edge - 1 : edge]
        )
        # right after an author-year citation it is glued to that citation, not to its names
        # or its closing bracket: "See (Smith, 2019)[12]" is one run of citations (#1392)
        if len(text[: node.open].rstrip()) in self._round_ends:
            glued = ""
        # past a lone accent dropped after the "x" of "3x¸[2]" it stands after "times" and a
        # space, as a second run reads it (#2192), not glued to "x" (#1360)
        if glued.isalnum() and self._spaced_at(edge):
            glued = " "
        if glued.isalnum() or self._after_label_or_sign(text, node.open):
            # no citation, and the later brackets of its run are of its kind, a label's
            # numbers or values, whatever they hold: "Table [1], [2] and [3]" and "It
            # holds[1], [2] and [3]" lose none to a citation pair, and "Table [1 to 3] and
            # [4]", a first run's "[1-3]", stays a run (#634); after a statistics word they
            # are not, so "CI [1, 3] and [12]" cites 12 (#151)
            self._run_as_printed(text, node)
            return None
        keys = _keys(inside, self.keys)
        if keys is None and not _NUMERIC.match(inside) and self._paged(inside) is None:
            if self.page_only.match(inside) and re.search(
                r"[\"”’']\s*\Z", _before(text, node.open)
            ):
                return [self._removed(text, node.open, node.close + 1, "page reference")]
            return None
        if glued == ")" and (
            _after_short_form(text, edge) or _after_long_form(text, edge, self.language)
        ):
            # a numeric citation glued to a definition ("(MLP)[3]", "(CNN)[12]", "MLP
            # (Multi-Layer Perceptron)[3]", #2640) is judged as if a space stood between them,
            # as a second run sees it once the acronyms step reads the definition (#2065)
            glued = ""
        if glued in (")", "]"):
            return None
        window = max(0, node.open - _LOOK_BACK)
        # judged on the words before it as a second run sees them, past the removals
        before = text[window : min(edge, node.open)].rstrip()
        previous = before.split()[-1] if before.split() else ""
        at_ref_word = self._is_ref_word(previous)
        # a lowercase "references" the reading says itself: where a citation after it is read,
        # the reading takes its place, so the noun is said once (#1282)
        noun = not at_ref_word and previous in (self.wording.reference, self.wording.references)
        if noun and self._noun_led(before[: len(before) - len(previous)].rstrip()):
            at_ref_word = True
        noun_start = node.open
        if noun and edge == node.open:
            noun_start = window + len(before) - len(previous)
        # a list is glued to a number after its last bracket: "[1]–[3]2" goes or stays whole,
        # as "[2]2" does (#1280)
        tail = self._lists[node.open][-1] if node.open in self._lists else node
        glued_number = _NUMBER_GLUED_AFTER.match(text, tail.close + 1) is not None
        if (
            glued_number
            and not self._said_as_a_word(text, tail.close + 1)
            # after a reference word "[2]2" reads as "Ref. [2] 2" does (#1283)
            and not (at_ref_word and text[tail.close + 1 : tail.close + 2].isdigit())
        ):
            self._list(node)  # its later brackets stay with it
            return None  # "[1; 3],1": read "3,1" would be a decimal on a second run
        if self._decimal_interval(inside):
            return None  # "[1,2; 3,4]": two German decimals, an interval, not sources
        if self._not_citations(text, node):
            return None
        if node.open in self._paired:
            return []  # a later bracket of a list: decided with the first (#257, #414)
        if self._interval_after_span(text, node, inside):
            return None
        self._numbered.add(node.open)
        if glued_number and not at_ref_word:  # and so said as a word
            # read, it would glue to the word ("und Quelle 2ein Kelvin"): it goes even where
            # the sentence needs it, as the glued word starts what a second run reads (#1232)
            what = "citation key" if keys else "numeric citation"
            if self._list(node) is not None:
                what = "list of citation keys" if keys else "list of numeric citations"
            return [self._removed(text, node.open, tail.close + 1, what)]
        # a list of brackets is one citation, decided here at its first: "[1], [2] and [3]"
        listed = self._list(node)
        end = node.close + 1
        held: str | tuple[str, ...] = inside
        if listed is not None:
            end = listed[-1].close + 1
            held = self._insides[node.open]
        printed = _printed(text[node.open : end])
        word = re.sub(r"\A\W*\d*", "", previous).lower()  # "8See" -> "see", "(see" -> "see"
        start = node.open
        if at_ref_word:
            start = window + len(before) - len(previous)
            if edge < node.open:
                # "Ref. (see https://x.org) [3, 4]": the reading takes the place of "Ref." and
                # the bracket goes, so neither edit crosses the removal between them
                return self._read_at_ref_word(
                    text, node.open, end, held, start, start + len(previous)
                )
            printed = _printed(text[start:end])
        elif self._before_object(text, word, end, node.close + 1):
            # between a preposition and its own object it is an aside: "between [3] 5 and 7
            # K" reads "between 5 and 7 kelvin", never "reference 3 5" (#1306)
            what = "citation key" if keys else "numeric citation"
            if listed is not None:
                what = "list of citation keys" if keys else "list of numeric citations"
            self._run_item(node, edge, glued_number, node.open, end, False, self._spoken(held))
            return [self._removed(text, node.open, end, what)]
        elif (
            not self._needed_after(before, word)
            and not self._after_interval_both(text, node)
            and not self._is_subject(text, at, end)
        ):
            paged_run = self._paged_or_runs.get(node.open)
            if paged_run is not None:
                return self._paged_or_aside(text, node, edge, noun_start, word, *paged_run)
            if listed is not None and self._needed_pair(node, word, keys is not None):
                # a pair after a word that needs two items ("both [1] and [3]", #624), or one
                # that "or" or keys join, which "and" or "or" makes needed: both are needed,
                # read as one (#257, D-668); an aside starts no sentence
                spoken = self._spoken(held)
                # read, so needed in a run with an author-year citation: "[1] or [3] and
                # (Smith, 2019)" keeps its pair (#111, #624)
                self._run_item(node, edge, glued_number, noun_start, end, True, spoken)
                printed = _printed(text[noun_start:end])
                reason = (
                    f'citations "{printed}" are part of the sentence: read as "{spoken}" (TP-04)'
                )
                return [(noun_start, end, EditKind.REPLACE, spoken, reason)]
            pair = self._pair(text, node) if listed is None else None
            if pair is not None:
                # a bracket of a run that "or" ends, which makes no list, reads as before
                # #414: an aside joined by "and" to the next bracket is a D-668 pair (#621);
                # a run whose first is no citation stays as printed whole (#634)
                self._paired.add(pair.open)
                other = text[pair.open + 1 : pair.close]
                # a paged bracket reads alone, or its page is heard as a reference (#625)
                both = (inside.strip(), other.strip())
                paged = any(self._paged(part) is not None for part in both)
                spoken = self._spoken(both if paged else f"{inside}, {other}")
                printed = _printed(text[noun_start : pair.close + 1])
                reason = (
                    f'citations "{printed}" are part of the sentence: read as "{spoken}" (TP-04)'
                )
                return [(noun_start, pair.close + 1, EditKind.REPLACE, spoken, reason)]
            what = "citation key" if keys else "numeric citation"
            if listed is not None:
                # an aside list goes whole, as one bracket "[1–3]" does (#414, D-791)
                what = "list of citation keys" if keys else "list of numeric citations"
                if not keys and node.open in self._pair_joins:
                    # one edit that names the pair as printed (#624 ruling, D-175)
                    what = "pair of numeric citations"
            spoken = self._spoken(held)
            self._run_item(node, edge, glued_number, node.open, end, False, spoken)
            return [self._removed(text, node.open, end, what)]
        paged_run = self._paged_or_runs.get(node.open)
        if paged_run is not None and (self.both_said in paged_run[1] or glued_number):
            # "and/or" makes no citation after it needed, so read bracket by bracket the run
            # would lose its later items and leave "and/or" alone: it reads whole, as the
            # needed pair of `_paged_or_aside` does (#2139); so does a run a number is glued
            # after, read after a reference word, with its own join words (#2085)
            end, spoken = self._paged_or_said(text, *paged_run)
            printed = _printed(text[node.open : end])
        else:
            spoken = self._spoken(held)
        plain = spoken
        # "( [53] discusses" keeps the space after the bracket: the reading changes the
        # citation only, and "(reference 53" glued would make "Eq. ( [1]" read "Equation" on
        # a second run (#2131)
        if self._starts_past_links(text, at if start == node.open else start):
            spoken = spoken[0].upper() + spoken[1:]
        self._run_item(node, edge, glued_number, start, end, True, spoken, plain)
        reason = f'citation "{printed}" is part of the sentence: read as "{spoken}" (TP-04)'
        if edge < node.open and not text[start - 1 : start].isspace():
            spoken = " " + spoken  # the removal before took the space: "and (Smith, 2019)[12]"
        if glued_number:
            # "Ref. [2]1 K" reads as "Ref. [2] 1 K" does: "Quelle 2 ein Kelvin" (#1232)
            spoken += " "
        return [(start, end, EditKind.REPLACE, spoken, reason)]

    def _needed_after(self, before: str, word: str) -> bool:
        """True if `before`, the text before a numeric citation, and `word`, its last word,
        make the citation part of the sentence: "discussed in [26]", "extends [12]"."""
        return (
            word in self.words.before
            or self.before_phrase.search(before) is not None
            or self.short_pointer.search(before) is not None
            or self._verb_object(before)
        ) and not any(before.lower().endswith(aside) for aside in self.words.asides)

    def _after_interval_both(self, text: str, node: _Bracket) -> bool:
        """True if `node` stands after "and/or" (German "und/oder", maybe spaced around "/")
        right after a statistics/maths interval bracket ("CI [1, 3] and/or [12]", #2236): the
        join links the citation to the sentence, not to another citation (#2139)."""
        at = self._square_at.get(node.open)
        if not at:
            return False
        prev = self._squares[at - 1]
        return (
            self.both_gap.fullmatch(text, prev.close + 1, node.open) is not None
            and self._not_citations(text, prev)
            and not self._after_label_or_sign(text, prev.open)
        )

    def _paged_or_aside(
        self,
        text: str,
        node: _Bracket,
        edge: int,
        start: int,
        word: str,
        items: list[list[_Bracket]],
        joins: list[str | None],
    ) -> list[_Found]:
        """The edit of an aside run of numeric brackets that holds a page and an "or", decided
        as the same run without the page (#2146): a pair that the join word makes needed is
        read whole, each item as it reads alone, as the needed pair reads ("reference 1 or
        reference 3, page 4", #1900), and so is one after a `word` that needs two items
        (#2139); a list of three or more goes whole, as "[1], [2] or [3]" does (#622,
        #624)."""
        end, spoken = self._paged_or_said(text, items, joins)
        # a word that joins as "or" does is kept as printed: "bzw." (#2059)
        join_word = self.words.or_word if joins[0] == "or" else joins[0]
        if len(items) == 2 and (join_word in self.words.before or word in self.words.pair_words):
            self._run_item(node, edge, False, start, end, True, spoken)
            printed = _printed(text[start:end])
            reason = f'citations "{printed}" are part of the sentence: read as "{spoken}" (TP-04)'
            return [(start, end, EditKind.REPLACE, spoken, reason)]
        self._run_item(node, edge, False, node.open, end, False, spoken)
        return [self._removed(text, node.open, end, "list of numeric citations")]

    def _paged_or_said(
        self, text: str, items: list[list[_Bracket]], joins: list[str | None]
    ) -> tuple[int, str]:
        """Where a run of numeric brackets that holds a page and an "or" ends, and its reading
        whole, each item as it reads alone (#2146); its later brackets are decided with it."""
        self._paired.update(bracket.open for item in items[1:] for bracket in item)
        self._paired.update(bracket.open for bracket in items[0][1:])
        said = {**self.or_said, "and": self.words.and_word, "or": self.words.or_word}
        readings = [self._spoken(self._run_inside(text, [item], [])) for item in items]
        spoken = readings[0] + "".join(
            (", " if join is None else f" {said[join]} ") + reading
            for join, reading in zip(joins, readings[1:], strict=True)
        )
        return items[-1][-1].close + 1, spoken

    def _run_item(
        self,
        node: _Bracket,
        edge: int,
        glued_number: bool,
        start: int,
        end: int,
        needed: bool,
        spoken: str,
        plain: str | None = None,
    ) -> None:
        """Keep a numeric citation's decision for `_runs_of_both_kinds`; one that a number
        after it glues to stays alone, as before #111. One that a removal before it moved
        was judged at `edge`, and starts at its bracket (#1392)."""
        if glued_number or node.children:
            return
        plain = spoken if plain is None else plain
        if edge == node.open:
            self._run_items[node.open] = _RunItem(start, end, needed, spoken, plain=plain)
        else:
            item = _RunItem(node.open, end, needed, spoken, plain=plain, judged=edge)
            self._run_items[node.open] = item

    def _runs_of_both_kinds(
        self, text: str, roots: list[_Bracket], produced: dict[int, list[_Found]]
    ) -> list[_Found]:
        """The edits, with every run of citations that holds an author-year one decided as
        one citation, as a run of numeric brackets is (D-791, #111, #1392): an aside run goes
        whole, so no "and" or "or" is left behind (#2015); a run that any of its citations
        or a word that needs two items ("between", "both", "either"; #624 ruling) makes
        needed reads each citation in printed order, the names kept (D-173). `produced`
        holds each root's edits; one pass over the roots."""
        # a page bracket that goes with the citation before it is no bracket of a run: "Smith
        # (2022)[p. 8], and (Lee, 2020)" (#2900)
        heads, reach = [], 0
        for node in roots:
            glued = node.close < reach and not produced[node.open]
            if node.open not in self._paired and not glued:
                heads.append(node)
            for edit in produced[node.open]:
                reach = max(reach, edit[1])
        for node in heads:
            if node.open not in self._run_items and not produced[node.open]:
                # it stays as printed, so a join word to an aside run goes with the run (#2141)
                self._run_items[node.open] = _RunItem(node.open, node.close + 1, False, whole=True)
        runs = self._run_groups(text, heads)
        found: list[_Found] = []
        for number, run in enumerate(runs):
            if self._one_run(text, runs, number):
                found += self._run_read(text, [self._run_items[node.open] for node in run])
            else:
                found += [edit for node in run for edit in produced[node.open]]
        found += [
            edit for node in roots if node.open in self._paired for edit in produced[node.open]
        ]
        return found

    def _inner_runs(self, text: str, children: list[_Bracket]) -> list[_Bracket | list[_Found]]:
        """The inner brackets of a bracket that stays, in printed order, each run of them
        that `_one_run` reads as one in its place as its edits: "( [53] and (Smith, 2019)
        discuss it)" reads its run as the text outside brackets would (#1396, #1392)."""
        runs = self._run_groups(text, [node for node in children if node.open not in self._paired])
        read: dict[int, list[_Found]] = {}
        for number, run in enumerate(runs):
            if self._one_run(text, runs, number):
                read[run[0].open] = self._run_read(
                    text, [self._run_items[node.open] for node in run]
                )
                read.update({node.open: [] for node in run[1:]})
        return [read.get(node.open, node) for node in children if read.get(node.open) != []]

    def _run_groups(self, text: str, heads: list[_Bracket]) -> list[list[_Bracket]]:
        """`heads` cut into runs: brackets one after another, each with a decision kept by
        `_run_item` or `_decided` and set apart only by a join or white space (#111, #1392).
        A run holds at most one bracket that keeps text of its own (#2016), and one that
        stays as printed only where a join word sets it apart (#2141) — before an aside
        citation, or after one only where a pair word needs both (#2579)."""
        runs: list[list[_Bracket]] = []
        keeps = False  # the last run holds a bracket that keeps text of its own
        for node in heads:
            item = self._run_items.get(node.open)
            if runs and item is not None:
                ahead = self._run_items.get(runs[-1][-1].open)
                first = self._run_items.get(runs[-1][0].open)
                whole = item.whole or (ahead is not None and ahead.whole)
                gap = self.run_word_join if whole else self.run_gap
                # a bracket that stays as printed after a citation ("ice (Smith, 2019) and
                # (to a lesser degree) water") may have its join word needed by the sentence,
                # so it joins the run only where a pair word needs both (#2579, #2227)
                after_pair = not item.whole or (
                    first is not None
                    and self._previous_word(text, first.start) in self.words.pair_words
                )
                if (
                    ahead is not None
                    and item.start == node.open
                    and not (item.keeps and keeps)
                    and after_pair
                    and (
                        gap.fullmatch(text, ahead.end, node.open)
                        or self._frame_gap(text, runs[-1][0], ahead.end, node.open)
                    )
                ):
                    runs[-1].append(node)
                    keeps = keeps or item.keeps
                    continue
            runs.append([node])
            keeps = item is not None and item.keeps
        return [part for run in runs for part in self._clauses(text, run)]

    def _clauses(self, text: str, run: list[_Bracket]) -> list[list[_Bracket]]:
        """`run`, cut at its first ";" where the sentence does not need it and a lower-case
        word follows it: the ";" then ends a clause, and the citations after it are the next
        one's subject ("It holds [1]; (Smith, 2019) shows more", #2151). A run of two is cut at
        ", and" where a word follows that can be the verb of the second (#2597)."""
        if len(run) < 2 or self._whole_heading:
            return [run]
        items = [self._run_items[node.open] for node in run]
        if self._starts_clause(text, items[0].place):
            return [run]  # nothing of the clause stands before the ";", which would hang
        for at, (ahead, item) in enumerate(itertools.pairwise(items), 1):
            if text[ahead.end : item.start].strip() == ";":
                if self._is_subject(text, item.start, items[-1].end) and not self._run_needed(
                    text, items
                ):
                    return [run[:at], run[at:]]
                break
        if (
            len(run) == 2
            and self._joined_clause(text, items[1].start, items[1].end)
            and not self._run_needed(text, items[:1])
        ):
            return [run[:1], run[1:]]
        return [run]

    def _subject_run(self, text: str, items: list[_RunItem]) -> bool:
        """True if a run of citations alone is the subject of its sentence or clause as a
        whole: "[1] (Smith, 2019) showed this", whose first alone is none (#2151)."""
        return (
            not self._whole_heading
            and not any(item.keeps for item in items)
            and self._is_subject(text, items[0].place, items[-1].end)
        )

    def _run_needed(self, text: str, items: list[_RunItem]) -> bool:
        """True if the sentence needs a run of citations, so that it is read whole."""
        first = items[0]
        # a later citation is the sentence's own only if it was judged on the words before
        # the run, past the removals there ("and (Smith, 2019)[12]" as "and [12]"), not on a
        # join of the run ("(Smith, 2019) and [12]")
        own = any(
            item.needed
            and (item is first or (item.judged is not None and item.judged <= first.start))
            for item in items
        )
        return (
            own
            or self._previous_word(text, first.start) in self.words.pair_words
            or self._subject_run(text, items)
        )

    def _one_run(self, text: str, runs: list[list[_Bracket]], number: int) -> bool:
        """True if run `number` is decided as one citation: two or more brackets, one an
        author-year one (a run of numeric ones alone is a list, D-791) or a word of
        `run_words` between two, which joins no list ("[1] sowie [2]", #1396), or a pair
        frame's second half ("sowohl [1] als auch [3]", #1401), or one that only as a whole
        is a subject ("[1]; [MH17] showed", #2151); a bracket glued
        on after it that holds no decision of its own leaves it decided bracket by bracket."""
        run = runs[number]
        if len(run) < 2:
            return False
        items = [self._run_items[node.open] for node in run]
        if (
            not any(item.names for item in items)
            and not any(
                self.run_word_gap.fullmatch(text, self._run_items[ahead.open].end, node.open)
                or self._frame_gap(text, run[0], self._run_items[ahead.open].end, node.open)
                for ahead, node in itertools.pairwise(run)
            )
            and (items[0].needed or not self._subject_run(text, items))
        ):
            return False
        if number + 1 < len(runs):
            end = self._run_items[run[-1].open].end
            return not _adjacent(text, end, runs[number + 1][0].open)
        return True

    def _frame_gap(self, text: str, head: _Bracket, end: int, position: int) -> bool:
        """True if the text from `end` to `position` is the second half of the pair frame whose
        first half stands right before the run that `head` starts: "sowohl [1] als auch [3]"
        (#1401)."""
        gap = self.frame_gaps.get(self._previous_word(text, self._run_items[head.open].start))
        return gap is not None and gap.fullmatch(text, end, position) is not None

    def _run_read(self, text: str, items: list[_RunItem]) -> list[_Found]:
        """The edits of one run of citations (#111, #1392): one removal for an aside, else
        each citation read and the joins between them kept, a space or nothing read as a
        comma, under one reason."""
        first, last = items[0], items[-1]
        printed = _printed(text[first.start : last.end])
        if not self._run_needed(text, items):
            held = next((item for item in items if item.keeps), None)
            if held is not None:
                return self._aside_around(text, items, held)
            start, end, kind, said, why = self._removed(
                text, first.start, last.end, "run of citations"
            )
            space = _SPACE.match(text, end)
            after = text[space.end() : space.end() + 1] if space else ""
            if text[start - 1 : start] in ("(", "[") and after not in ("", ")", "]"):
                # a run that opens a bracket takes the space after it along: "((Smith, 2019),
                # [3] Lee)" reads "(Lee)", as its removals one by one did (#1508)
                end += len(space.group()) if space else 0
            return [(start, end, kind, said, why)]
        # where only a space or nothing sets a citation apart from the one before, a comma
        # is read there, so the two never run together ("Smithreference 12", #1392)
        bare = [
            number > 0 and not text[items[number - 1].end : item.start].strip()
            for number, item in enumerate(items)
        ]
        # only the run's first reading may start a sentence
        readings = [item.spoken if item is first else item.plain or item.spoken for item in items]
        if not first.names and self._starts_past_links(text, first.place):
            readings[0] = readings[0][:1].upper() + readings[0][1:]  # judged an aside alone
        said = []
        for number, item in enumerate(items):
            if bare[number]:
                said.append(self.wording.list_comma)
            elif number:
                said.append(_SPACE.sub(" ", text[items[number - 1].end : item.start]))
            if item.keeps:
                said.append(_printed(_kept_form(text, item)))
                continue
            said.append(self._names_said(text, item.names) if item.names else readings[number])
        spoken = "".join(said)
        reason = f'citations "{printed}" are part of the sentence: read as "{spoken}" (TP-04)'
        found: list[_Found] = []
        for at, item in enumerate(items):
            start = items[at - 1].end if bare[at] else item.start
            comma = self.wording.list_comma if bare[at] else ""
            if item is first and item.place < start and text[item.place].isspace():
                comma = " "  # the removal before took the space: "; (see [5])[1] (Smith, 2019)"
            if item.keeps:
                # the short form stays as printed, its citation an aside (#2016), and a
                # bracket that stays as printed stays (#2141)
                found += item.kept
                continue
            if not item.names:
                found.append((start, item.end, EditKind.REPLACE, comma + readings[at], reason))
                continue
            names = item.names
            kind = EditKind.REPLACE if comma else EditKind.REMOVE
            found.append((start, names[0][0], kind, comma, reason))
            for number in range(1, len(names)):
                join = (
                    self.wording.list_and if number == len(names) - 1 else self.wording.list_comma
                )
                found.append(
                    (names[number - 1][1], names[number][0], EditKind.REPLACE, join, reason)
                )
            found.append((names[-1][1], item.end, EditKind.REMOVE, "", reason))
        return [edit for edit in found if edit[0] < edit[1]]

    def _aside_around(self, text: str, items: list[_RunItem], held: _RunItem) -> list[_Found]:
        """The edits of an aside run that holds `held`, a bracket that keeps text of its
        own: the brackets before it and after it go, each side with its joins in one
        removal, and `held` reads as it reads alone (#2016, #2141)."""
        first, last = items[0], items[-1]
        head = _printed(text[held.start : held.end])
        found = list(held.kept)
        if first is not held:
            before = _printed(text[first.start : held.start])
            reason = (
                f'run of citations "{before}" joined to the bracket "{head}" is not read; the '
                "bracket's own text stays (TP-03)"
            )
            found.append((first.start, held.start, EditKind.REMOVE, "", reason))
        if last is not held:
            rest = _printed(text[held.end : last.end])
            if first is held and any(end == held.end - 1 for _, end, *_ in held.kept):
                reason = (
                    f'run of citations "{rest}" joined to the aside citation that ends "{head}" '
                    "is not read (TP-03)"
                )
            else:
                reason = (
                    f'run of citations "{rest}" joined to the bracket "{head}" is not read; the '
                    "bracket's own text stays (TP-03)"
                )
            found.append((held.end, last.end, EditKind.REMOVE, "", reason))
        return sorted(found)

    def _names_said(self, text: str, names: tuple[tuple[int, int], ...]) -> str:
        """An author-year citation's names as a reason quotes them, joined as `_subject`
        joins them."""
        said = [_printed(text[start:end]) for start, end in names]
        if len(said) == 1:
            return said[0]
        return self.wording.list_comma.join(said[:-1]) + self.wording.list_and + said[-1]

    def _bracket_lists(self, text: str, roots: list[_Bracket]) -> dict[int, list[_Bracket]]:
        """The lists of square brackets in this look, each by its first bracket's opening: its
        later brackets (#257, D-668; #414, D-791).

        A list is a run of two or more square brackets of one kind (whole numbers, lists and
        ranges, or listed keys; no page, no German decimal interval) set off only by "," and
        "and": "[1], [2] and [3]", "[1, 2], [3]", "[MH17], [Fa14] and [Ka20]", and "[1] and [2],
        [3]" too (read "references 1 and 2, here" bracket by bracket before); numbers also by
        "or", alone or mixed with "and" (#622, #1255), and by "&" as by "and" (#1401). Numeric
        brackets joined by dashes are one item, a range, as "[1–3]" is: alone ("[1]–[3]",
        #623) or in a longer run ("[1]–[3], [5]", #1239), holding lists or chained ("[1,
        2]–[3]", "[1]–[3]–[5]", #1280).
        A later bracket that a number is glued after is a run's last, so the run goes or
        stays as printed whole, as "[2]2" does, whatever joins it (#1280, #2085). Whether the
        brackets are citations at all (no interval, no label's number) is decided at the first
        one in `_numeric`, as for one bracket: with only "," and "and" between them, a later
        bracket is an interval only after an interval ("CIs [1, 3], [2, 4]"). Where the first
        is no citation after a label word, a sign or glued to a word ("Table [1], [2] and
        [3]"), the brackets joined on to it are of its kind and the whole run stays as
        printed, whatever they hold (`_run_as_printed`, #634); after a statistics word ("CI
        [1, 3] and [12]") they read one by one (#151). A run that "or" joins on to a bracket
        that cannot join it (a key, a page in an "or" run) is a list all the same, so no
        reference of it goes unheard: "See [1], [2] or [3, p. 4]" reads "references 1 and 2
        or reference 3, page 4", as "[1, 2] or [3, p. 4]" does (#1900; no list before, and
        its second bracket went as an aside, #414). ";" joins as "," does only in a run the
        sentence needs (`_run_past_semicolons`, #2151). One pass over
        the square brackets in text order, each gap read once, so a block of n brackets costs
        O(n)."""
        squares: list[_Bracket] = []
        stack = list(roots)
        while stack:
            node = stack.pop()
            if text[node.open] == "[":
                squares.append(node)
            stack += node.children
        squares.sort(key=lambda node: node.open)
        lists: dict[int, list[_Bracket]] = {}
        self._following, self._insides, self._pair_joins = {}, {}, {}
        self._paged_or_runs = {}
        self._no_subject_until = -1
        self._squares, self._square_at = squares, {node.open: at for at, node in enumerate(squares)}
        first = 0
        while first < len(squares):
            head = squares[first]
            if self._not_citations(text, head):
                # an interval, label's number or bracket after a maths sign heads no citation
                # run: the brackets after it form a run of their own (#2212), while a label's
                # or sign's run stays as printed through `_run_as_printed` (#634)
                first += 1
                continue
            last, items, joins = self._run(text, squares, first, pages=True)
            subject = self._subject_after_phrase(text, items, joins)
            if subject is None and len(items) == 2 and self._aside_then_clause(text, items):
                subject = 1
            if subject is not None:
                items, joins = items[:subject], joins[: subject - 1]
                last = self._square_at[items[-1][-1].open]
                self._following.pop(items[-1][-1].open, None)
            paged = [self._paged_item(text, item) for item in items]
            if any(paged) and any(join not in (None, "and") for join in joins):
                self._paged_or_runs[head.open] = (items, joins)
            if head.open in self._paged_or_runs and not _NUMBER_GLUED_AFTER.match(
                text, items[-1][-1].close + 1
            ):
                # a page in an "or" run is #622's question: its brackets read as before #625
                # where the run is needed; an aside run is decided as the same run without
                # the page, so no reference and no join word of it is left alone (#2146).
                # One a number is glued after goes or stays as printed whole, as "[2]2" does
                # (#2085)
                last, items, joins = self._run(text, squares, first, pages=False)
                paged = [False] * len(items)
            wider = self._run_past_semicolons(text, squares, first, last)
            if wider is not None:
                last, items, joins = wider
                paged = [self._paged_item(text, item) for item in items]
            if last > first:
                lists[head.open] = squares[first + 1 : last + 1]
                self._insides[head.open] = (
                    self._paged_groups(text, items, paged)
                    if any(paged)
                    else self._run_inside(text, items, joins)
                )
                if len(joins) == 1 and joins[0] is not None:
                    self._pair_joins[head.open] = joins[0]
            first = last + 1
        return lists

    def _subject_after_phrase(
        self, text: str, items: list[list[_Bracket]], joins: list[str | None]
    ) -> int | None:
        """The item of a run of square brackets that starts the subject of the clause, or None:
        the one after the run's last plain comma, where an opening phrase needs the brackets
        before it and a word follows the run that can be the verb ("In contrast to [1], [2]
        shows this", #2591). A phrase that only names where a thing stands keeps its list, as
        with ";" (`_only_opens`, #2581): "As shown in [1], [2] noise grows"."""
        head, end = items[0][0], items[-1][-1].close + 1
        cut = next(
            (
                number
                for number in range(len(joins), 0, -1)
                if joins[number - 1] is None
                and "," in text[items[number - 1][-1].close + 1 : items[number][0].open]
            ),
            None,
        )
        if cut is None or not self._can_be_verb(text, end):
            return None
        if any(join not in (None, "and") for join in joins) and any(
            self._paged_item(text, item) for item in items
        ):
            return None  # a page in an "or" run reads as before (#2146)
        before = text[max(0, head.open - _LOOK_BACK) : head.open].rstrip()
        previous = before.split()[-1] if before.split() else ""
        word = self._previous_word(text, head.open)
        if (
            previous.lower() in self.words.plural_refs
            or word in self.words.pair_words
            or not (self._needed_after(before, word) or self._is_ref_word(previous))
            or not self._phrase_opens(text, head.open)
            or self._only_opens(text, head.open, contrasts=False)
        ):
            return None
        return cut

    def _aside_then_clause(self, text: str, items: list[list[_Bracket]]) -> bool:
        """True if the first of two square brackets is an aside and ", and" after it opens the
        clause of the second: "It grows [1], and [2] shows less" (#2597)."""
        head = items[0][0]
        if not self._joined_clause(text, items[1][0].open, items[1][-1].close + 1):
            return False
        before = text[max(0, head.open - _LOOK_BACK) : head.open].rstrip()
        previous = before.split()[-1] if before.split() else ""
        word = self._previous_word(text, head.open)
        return not (
            self._is_ref_word(previous)
            or previous in (self.wording.reference, self.wording.references)
            or self._needed_after(before, word)
            or word in self.words.pair_words
            or text[head.open - 1 : head.open].isalnum()
            or self._not_citations(text, head)
            or self._starts_clause(text, head.open)
        )

    def _joined_clause(self, text: str, start: int, end: int) -> bool:
        """True if ", and" or ", but" stands before a citation and a word that can be its verb
        after it (#2597)."""
        return self._after_conjunction(text, start) == "joins" and self._can_be_verb(text, end)

    def _run_past_semicolons(
        self, text: str, squares: list[_Bracket], first: int, last: int
    ) -> tuple[int, list[list[_Bracket]], list[str | None]] | None:
        """The run of brackets that starts at `squares[first]`, going on past `last` where
        ";" joins the next one as "," does, or None where ";" joins nothing (#2151): only a
        run the sentence needs goes on, by the words before it ("In [1]; [2], it") or as the
        subject ("[1]; [2] showed"); after an aside ";" ends a clause. A run that is no
        subject is read once for all its brackets, so a long one costs linear time."""
        if last + 1 >= len(squares) or not self.semicolon_gap.fullmatch(
            text, squares[last].close + 1, squares[last + 1].open
        ):
            return None
        head = squares[first]
        before = text[max(0, head.open - _LOOK_BACK) : head.open].rstrip()
        previous = before.split()[-1] if before.split() else ""
        word = re.sub(r"\A\W*\d*", "", previous).lower()
        noun = previous in (self.wording.reference, self.wording.references)
        led = (
            self._is_ref_word(previous)
            or (noun and self._noun_led(before[: len(before) - len(previous)].rstrip()))
            or self._needed_after(before, word)
            or self._after_interval_both(text, head)
        )
        if not led and (
            self._whole_heading
            or first <= self._no_subject_until
            or not self._starts_clause(text, head.open)
        ):
            return None
        if (
            text[head.open - 1 : head.open].isalnum()
            or self._not_citations(text, head)
            or self._interval_after_span(text, head, text[head.open + 1 : head.close])
        ):
            return None
        wide, items, joins = self._run(text, squares, first, pages=True, semicolons=True)
        end = squares[wide].close + 1
        if not led and not self._is_subject(text, head.open, end):
            self._no_subject_until = wide
            return None
        if (
            wide == last
            or _NUMBER_GLUED_AFTER.match(text, end)
            or (led and self._before_object(text, word, end))
            # a page in an "or" run reads as before (#2146)
            or (
                any(join not in (None, "and") for join in joins)
                and any(self._paged_item(text, item) for item in items)
            )
        ):
            return None
        if (
            led
            and previous.lower() not in self.words.plural_refs
            and _LOWER_NEXT.match(text, end)
            and not self._only_links_after(text, end)
            and not self._only_opens(text, head.open)
        ):
            return None  # "This is shown in [1]; [2] shows more": the next clause's (#2581)
        return wide, items, joins

    def _only_opens(self, text: str, position: int, contrasts: bool = True) -> bool:
        """True if the words before a citation at `position` that needs them are a phrase that
        opens its sentence or clause, or a reference word alone: "As in [1]", "Ref. [1]". Any
        other words may be a clause of their own (#2581). Without `contrasts`, not one of
        `CitationWords.contrasts`: "Unlike [1]" (#2591)."""
        before = _before(text, position)
        phrase = self.opening_phrase.search(before)
        if (
            phrase is not None
            and not contrasts
            and not self.words.contrasts.isdisjoint(phrase.group().lower().split())
        ):
            return False
        return phrase is not None and self._starts_clause(
            text, position - len(before) + phrase.start()
        )

    def _run(
        self,
        text: str,
        squares: list[_Bracket],
        first: int,
        pages: bool,
        semicolons: bool = False,
    ) -> tuple[int, list[list[_Bracket]], list[str | None]]:
        """The run of brackets that starts at `squares[first]`: the index of its last bracket,
        its items and the join word before each later item; with `pages`, a numeric bracket
        with a page is an item too ("[12, p. 3], [4] and [5]", #625); with `semicolons`, ";"
        joins as "," does (#2151)."""
        kind = self._item_kind(text, squares[first], pages)
        last = self._item_end(text, squares, first, kind)
        items = [squares[first : last + 1]]
        joins: list[str | None] = []
        # nothing is joined on after a bracket a number is glued to
        glued = _NUMBER_GLUED_AFTER.match(text, squares[last].close + 1) is not None
        while kind is not None and not glued and last + 1 < len(squares):
            ahead = squares[last + 1]
            gap = self.list_gap.fullmatch(text, squares[last].close + 1, ahead.open)
            join = "and" if gap is not None and gap["join"] is not None else None
            if gap is None and semicolons:
                gap = self.semicolon_gap.fullmatch(text, squares[last].close + 1, ahead.open)
                join = "and" if gap is not None and gap["join"] is not None else None
            if gap is None and kind == "numbers":
                gap = self.ampersand_gap.fullmatch(text, squares[last].close + 1, ahead.open)
                join = "and"
            if gap is None and kind == "numbers":
                gap = self.or_gap.fullmatch(text, squares[last].close + 1, ahead.open)
                # "or", or the word printed that joins as "or" does: "bzw." (#2059); "and /
                # or" as "and/or" (#2139)
                word = None if gap is None else _SPACE.sub("", gap["word"])
                join = "or" if word is None or word == self.words.or_word else word
            if gap is None:
                # side by side, a space or nothing between them, they are one list too, so a
                # needed word reads them all and never half the run: "Between [1][2] it lies"
                # (#1306)
                gap = _BARE_GAP.fullmatch(text, squares[last].close + 1, ahead.open)
                join = None
            if gap is None or self._item_kind(text, ahead, pages) != kind:
                break
            end = self._item_end(text, squares, last + 1, kind)
            # a bracket a number is glued after is the run's last, and the run goes or stays
            # as printed whole, as "[2]2" does: cut before it, its first would go as an aside
            # and leave its join ("It holds, [5]2", #2085), or lose "between" an object
            glued = _NUMBER_GLUED_AFTER.match(text, squares[end].close + 1) is not None
            self._following[squares[last].open] = ahead
            items.append(squares[last + 1 : end + 1])
            joins.append(join)
            last = end
        return last, items, joins

    def _is_ref_word(self, word: str) -> bool:
        return word.lower() in self.words.refs or word in self.words.ref_words

    def _paged_item(self, text: str, item: list[_Bracket]) -> bool:
        """True for an item of a run that is one numeric source with its page."""
        node = item[0]
        inside = text[node.open + 1 : node.close]
        return len(item) == 1 and not _NUMERIC.match(inside) and self._paged(inside) is not None

    def _paged_groups(
        self, text: str, items: list[list[_Bracket]], paged: list[bool]
    ) -> tuple[str, ...]:
        """What a run that holds a page holds, as `_spoken` reads it: each paged item alone,
        the items between them as one run ("12, p. 3", "4, 5"), so each reads with its own
        noun and no page is heard as a list of pages (#625)."""
        groups: list[str] = []
        between: list[list[_Bracket]] = []
        for item, has_page in zip(items, paged, strict=True):
            if not has_page:
                between.append(item)
                continue
            if between:
                groups.append(self._run_inside(text, between, [None] * (len(between) - 1)))
                between = []
            groups.append(text[item[0].open + 1 : item[0].close].strip())
        if between:
            groups.append(self._run_inside(text, between, [None] * (len(between) - 1)))
        return tuple(groups)

    def _item_end(self, text: str, squares: list[_Bracket], at: int, kind: str | None) -> int:
        """Where the item of a run that starts at `squares[at]` ends: at the last bracket of
        a range of numeric brackets joined by dashes, read as one bracket with the dash
        between the inner ends ("[1]–[3]" as "[1–3]", #623, #1239; "[1, 2]–[3]" as "[1,
        2–3]", "[1]–[3]–[5]" in printed order, #1280), else at its own. A page or a German
        decimal interval is no end of a range."""
        if kind != "numbers":
            return at
        while (
            at + 1 < len(squares)
            and _RANGE_GAP.fullmatch(text, squares[at].close + 1, squares[at + 1].open)
            and all(self._plain_numbers(text, node) for node in squares[at : at + 2])
        ):
            at += 1
        return at

    def _plain_numbers(self, text: str, node: _Bracket) -> bool:
        """True for a square bracket of citation numbers alone: no page, no key, no German
        decimal interval."""
        inside = text[node.open + 1 : node.close]
        return _NUMERIC.match(inside) is not None and not self._decimal_interval(inside)

    def _run_inside(self, text: str, items: list[list[_Bracket]], joins: list[str | None]) -> str:
        """What a run of brackets holds, as `_spoken` reads it: "1, 2, 3" for a run joined by
        "and" (`_spoken` says the "and"), "1, 2 or 3" for one joined by "or" (#622), "1–3, 5"
        with a range of two brackets (#1239); a run that mixes "and" and "or" keeps each join
        word where it stands, "1, 2 and 3 or 4", as no one join word says it (#622 ruling,
        #1255). So does any run that "or" joins, and a bracket's own list in it closes with
        "and", so "or" joins no sources it does not join in print: "[5] or [1, 2]" is "5 or 1
        and 2", not "5, 1 or 2"; an "and" printed after the bracket closes it itself ("[5] or
        [1, 2] and [7]" is "5 or 1, 2 and 7", #2086)."""
        held = [
            "–".join(text[node.open + 1 : node.close].strip() for node in item)
            if len(item) > 1
            else text[item[0].open + 1 : item[0].close]
            for item in items
        ]
        said = {**self.or_said, "and": self.words.and_word, "or": self.words.or_word}
        if all(join in (None, "and") for join in joins):
            return ", ".join(held)
        closed = [
            _closed(item, self.words.and_word)
            if (joins[number] if number < len(joins) else None) != "and"
            else item
            for number, item in enumerate(held)
        ]
        return closed[0] + "".join(
            (", " if join is None else f" {said[join]} ") + item
            for join, item in zip(joins, closed[1:], strict=True)
        )

    def _item_kind(self, text: str, node: _Bracket, pages: bool = False) -> str | None:
        """What a square bracket holds as an item of a list: "numbers", "keys" or None; with
        `pages`, one numeric source with its page counts as "numbers" (#625)."""
        inside = text[node.open + 1 : node.close]
        if self._decimal_interval(inside):
            return None
        if _keys(inside, self.keys) is not None:
            return "keys"
        if _NUMERIC.match(inside):
            return "numbers"
        paged = self._paged(inside) if pages else None
        return "numbers" if paged is not None and _NUMERIC.match(paged[0]) else None

    def _list(self, node: _Bracket) -> list[_Bracket] | None:
        """The list that starts at `node`, its later brackets now taken along, or None if it
        starts no list. Siblings are decided left to right (`_visit`), so no later bracket of
        a list is decided before its first (never in 10,000 random texts,
        `plans/b9-mutants/search_414k.py`)."""
        found = self._lists.get(node.open)
        if found is None:
            return None
        self._paired.update(item.open for item in found)
        return found

    def _pair(self, text: str, node: _Bracket) -> _Bracket | None:
        """The next bracket of the run, if `node` heads no list of it and "and" alone joins
        them, and "and" makes a citation after it needed (#257, D-668), as before #414. The
        next one is never decided yet: siblings are decided left to right, and a list that
        took it would have taken `node` too (mutant 621-h)."""
        ahead = self._following.get(node.open)
        if ahead is None or self.words.and_word not in self.words.before:
            return None
        if self.pair_gap.fullmatch(text, node.close + 1, ahead.open) is None:
            return None
        return ahead

    def _needed_pair(self, node: _Bracket, word: str, keys: bool) -> bool:
        """True for an aside list of two items joined by "or" ("[1] or [3]", #622) or of two
        keys joined by "and" (#257, D-668), when the join word makes a citation after it
        needed: then the first is needed too; an item may be a range of two brackets ("[1] or
        [3]–[5]", #1239). Numbers joined by "and" are needed only after a `word` that needs
        two items ("both [1] and [3]"); elsewhere they go whole, as an aside list of three
        does (#624 ruling). After such a word any pair is needed (#2139)."""
        join = self._pair_joins.get(node.open)
        if join is None:
            return False
        if word in self.words.pair_words:
            # whatever joins them: "both [1] and/or [3]", where "and/or" makes no citation
            # after it needed (#2139)
            return True
        if join == "and" and not keys:
            return False
        # a word that joins as "or" does is kept as printed: "bzw." (#2059)
        join_word = {"and": self.words.and_word, "or": self.words.or_word}.get(join, join)
        return join_word in self.words.before

    def _paged(self, inside: str) -> tuple[str, str] | None:
        """One source and its page, as the source and the page's reading: "12, p. 3" is "12"
        and "page 3", "12, S. 3–5" "12" and "Seiten 3 bis 5" (#257, D-668)."""
        match = self.paged.match(inside)
        if match is None:
            return None
        source = match["source"]
        if not _NUMERIC.match(source) and _keys(source, self.keys) is None:
            return None
        page, pages = self.words.page_words
        if match["last"]:
            return source, f"{pages} {match['first']} {self.wording.range_to} {match['last']}"
        return source, f"{page} {match['first']}"

    def _read_at_ref_word(
        self,
        text: str,
        opening: int,
        closed: int,
        inside: str | tuple[str, ...],
        start: int,
        end: int,
    ) -> list[_Found]:
        """A numeric citation (or a list of them, from `opening` to `closed`) after its
        reference word with a removal between them: the reading in place of the word, the
        brackets removed."""
        spoken = self._spoken(inside)
        if self._starts_sentence(text, start):
            spoken = spoken[0].upper() + spoken[1:]
        printed = _printed(text[start:end] + " " + text[opening:closed])
        reason = f'citation "{printed}" is part of the sentence: read as "{spoken}" (TP-04)'
        return [
            (start, end, EditKind.REPLACE, spoken, reason),
            (opening, closed, EditKind.REMOVE, "", reason),
        ]

    def _decimal_interval(self, inside: str) -> bool:
        """True if a square bracket holding `inside` is a German interval of decimals
        ("1,2; 3,4"), not sources (#101)."""
        return self.language == "de" and ";" in inside and bool(_DECIMAL_COMMA.search(inside))

    def _not_citations(self, text: str, node: _Bracket) -> bool:
        """True if the square bracket `node` holds an interval, a label's number or a law report's
        year ("[1999] 2 AC 1"), not citations: after a maths sign, a label word ("Eq."), a
        percentage, or a confidence interval word ("CI", "KI", "Konfidenzintervall", D-450), or
        holding a two-number interval after an interval name ("IQR", "range", "min–max", "SD",
        "CrI", "HDI", "Spannweite", "IQA", #2578) or joined on to one ("ranges [1, 3] and [2, 4]"),
        or where the statistics step reads a confidence interval ("CIs [1, 3] and [2, 4]", #151). A
        single number after an interval word ("range [1]") stays a citation."""
        position = node.open
        if self._after_label_or_sign(text, position):
            return True
        if _LAW_REPORT.match(text, position):
            return True
        if node.close - position == 2 and _CHOSEN[self.language].search(_before(text, position)):
            return True  # "Press [1] to go on" (#2806)
        if self._matrix_or_vector(text, node):
            return True
        if _YEAR_THEN_WORD.match(text, position) and self._after_article(text, position):
            return True  # "The [2010] budget": no source stands before a noun (#2799)
        if self._after_ci_word(text, position):
            return True
        inside = text[node.open + 1 : node.close]
        if _INTERVAL_PAIR.fullmatch(inside) and (
            self._after_interval_word(text, position) or self._joined_to_interval(text, node)
        ):
            return True
        return position in self._intervals(text)

    def _matrix_or_vector(self, text: str, node: _Bracket) -> bool:
        """True if the square bracket `node` is a row of a matrix, a vector or a scale after its
        word: "matrix [[1, 2], [3, 4]]", "vector [1, 2, 3]", "a scale of [1, 5]" (#2808). A vector's
        numbers must be no list of sources: not ascending, or counting up from 0 or 1."""
        position = node.open
        inside = text[position + 1 : node.close]
        if len(inside) > _LOOK_BACK or _NUMBER_LIST.fullmatch(inside) is None:
            return False
        before = _before(text, position)
        if _NAMES_A_SCALE.search(before):
            return _INTERVAL_PAIR.fullmatch(inside) is not None
        numbers = [int(number) for number in inside.split(",")]
        if _NAMES_A_VECTOR.search(before):
            ascending = all(a < b for a, b in itertools.pairwise(numbers))
            counted = len(numbers) > 2 and numbers in (
                list(range(len(numbers))),
                list(range(1, len(numbers) + 1)),
            )
            return counted or not ascending
        start = max(0, position - _LOOK_BACK)
        for opening in re.finditer(r"\[(?=\s*\[)", text[start : position + 1]):
            at = start + opening.start()
            matrix = _MATRIX.match(text, at)
            if matrix is None or not at < position < matrix.end():
                continue
            if matrix.end() - at > _LOOK_BACK:
                return False  # its last rows would not see its start: all rows go alike
            rows = {row.count(",") for row in re.findall(_MATRIX_ROW, matrix[0])}
            return len(rows) == 1 and _NAMES_A_MATRIX.search(_before(text, at)) is not None
        return False

    def _after_article(self, text: str, position: int) -> bool:
        words = _before(text, position).split()
        return bool(words) and words[-1].lower() in self.words.articles

    def _after_ci_word(self, text: str, position: int) -> bool:
        """True if a confidence-interval word ("CI", "KI", "confidence interval",
        "Konfidenzintervall", also after a hyphen like "95 %-KI") stands right before
        `position`, matching both printed and statistics-read forms (D-577). A German "KI"
        counts only after a percentage: alone it is Künstliche Intelligenz, whose sources
        "KI [3]" are, unless the statistics step reads an interval there (#2652)."""
        before = self._as_said(text, position).rstrip()
        if not before:
            return False
        if self.language == "en" and _CONFIDENCE_INTERVAL_EN.search(before):
            return True
        previous = before.split()[-1]
        cleaned = previous.lower().lstrip("([\"'“„‘«‹").rstrip(":")
        ci_words = _CI_SINGLE_WORDS.get(self.language, frozenset())
        name = cleaned.rsplit("-", 1)[-1]
        if name in ("ki", "kis"):
            head = before.rstrip(":")[: -len(name)].rstrip("- \u00a0")
            return _PERCENT_TOKEN.search(head) is not None
        return cleaned in ci_words or name in ci_words

    def _after_interval_word(self, text: str, position: int) -> bool:
        """True if an interval name stands right before `position`, with optional opening
        punctuation or a trailing colon ("(IQR [1, 3])", "(range: [1, 3])", "(min–max [1, 3])",
        "95 %-CrI [1; 3]", #2578)."""
        before = self._as_said(text, position).rstrip()
        if not before:
            return False
        if _BOUNDS_NAME.search(before):
            return True
        tokens = before.split()
        previous = tokens[-1]
        cleaned = previous.lower().lstrip("([\"'“„‘«‹").rstrip(":")
        if cleaned in self.words.maths:
            return True
        if "-" in cleaned:
            prefix, tail = cleaned.rsplit("-", 1)
            if (
                tail in self.words.maths
                and (tail not in _NO_HYPHEN_TAIL or _PERCENT_TOKEN.search(prefix) is not None)
            ) or (tail in _PERCENT_INTERVAL_WORDS and _PERCENT_TOKEN.search(prefix) is not None):
                return True
        if "%" in cleaned:
            tail = cleaned.rsplit("%", 1)[-1]
            if tail in self.words.maths or tail in _PERCENT_INTERVAL_WORDS:
                return True
        return (
            cleaned in _PERCENT_INTERVAL_WORDS
            and len(tokens) >= 2
            and _PERCENT_TOKEN.search(tokens[-2]) is not None
        )

    def _joined_to_interval(self, text: str, node: _Bracket) -> bool:
        """True if `node` is joined by ",", "and", "or" or "&" to an interval bracket after an
        interval word, within `_MAX_JOINED_INTERVALS` brackets in all ("ranges [1, 3] and
        [2, 4]", "IQRs [1.2, 3.4] and [2, 4]", #2578). Confidence-interval chains after "CI"
        or "KI" stay governed by `_intervals` so both steps agree on every bracket (#151)."""
        at = self._square_at.get(node.open)
        if at is None:
            return False
        steps = 0
        while at > 0 and steps < _MAX_JOINED_INTERVALS - 1:
            prev = self._squares[at - 1]
            if not self.interval_join.fullmatch(text, prev.close + 1, self._squares[at].open):
                return False
            if not _CHAIN_INTERVAL.fullmatch(text[prev.open + 1 : prev.close]):
                return False
            if self._after_ci_word(text, prev.open):
                return False
            if self._after_interval_word(text, prev.open):
                return True
            at -= 1
            steps += 1
        return False

    def _after_label_or_sign(self, text: str, position: int) -> bool:
        """True if the square bracket at `position` stands after a maths sign (as printed, as
        the statistics step says it, or as the units step does after a letter), a percentage
        or a label word ("Table", "Eq.")."""
        before = self._as_said(text, position).rstrip()
        previous = before.split()[-1] if before.split() else ""
        if self.said_sign.search(before) or self.said_operator.search(before):
            return True
        # "⇐= [5]" is judged as "⇐ [5]", where the citation goes (#1408), and "←− [5]" as
        # "← [5]", where the bracket stays (#2180): a second run sees only the one arrow
        previous = one_arrow_at_end(previous)
        return bool(previous) and (
            (previous[-1] in _MATHS_SIGNS and _ASCII_ARROW_END.search(previous) is None)
            or _is_label_word(previous.lstrip("(["), self.words.numbered)
            or previous.endswith("%")
            # "50 %" is "50 Prozent" once read, so a second run decides the same
            or (previous == self.words.percent_said and _NUMBER_BEFORE.search(before) is not None)
        )

    def _run_as_printed(self, text: str, node: _Bracket) -> None:
        """Keep the later brackets of the run that `node` starts as printed, as `node` is: each
        square bracket that only "," ";" "and", "or" or a dash joins on, judged on the joins
        alone, so a bracket a later step reads ("[1-3]" as "[1 to 3]", "[2x]" as "[2 times]")
        keeps the run on a second run (#634). Each bracket is passed once per look."""
        at = self._square_at.get(node.open)
        while at is not None and at + 1 < len(self._squares):
            here, ahead = self._squares[at], self._squares[at + 1]
            if ahead.open in self._paired or not self.printed_gap.fullmatch(
                text, here.close + 1, ahead.open
            ):
                return
            self._paired.add(ahead.open)
            at += 1

    def _intervals(self, text: str) -> frozenset[int]:
        """The square brackets that open a reading of the statistics step in this block: its
        intervals', which this step leaves alone, so the two steps agree on every joined pair
        (#151); in German "KI [1,2; 3,4]" too (#101). Asked of the text as read, without the
        characters the Unicode step removes, then mapped back (#208). Worked out once."""
        if self._intervals_of[0] != text:
            found = through_clean_up(text, self._statistics_openings)
            self._intervals_of = (text, frozenset(start for start, _ in found))
        return self._intervals_of[1]

    def _statistics_openings(self, read: str) -> list[tuple[int, int]]:
        return [
            (r.start, r.start + 1)
            for r in readings_of("statistics", read, self.language)
            if read[r.start] == "["
        ]

    def _spoken(self, inside: str | tuple[str, ...]) -> str:
        """The reading of a needed citation: "references 53 and 58", "Quelle MH17" (a key as
        printed, D-646); with its page: "reference 12, page 3" (#257, D-668). A list that holds
        a page reads its groups in printed order, with "and" after a paged one and before the
        last, so no page is heard as a list of pages: "reference 12, page 3, and references 4
        and 5" (#625)."""
        if isinstance(inside, tuple):
            said = [self._spoken(group) for group in inside]
            paged = [self._paged(group) is not None for group in inside]
            reading = said[0]
            for number, group in enumerate(said[1:], 1):
                joined = paged[number - 1] or number == len(said) - 1
                reading += f", {self.words.and_word} " if joined else ", "
                reading += group
            return reading
        paged = self._paged(inside)
        if paged is not None:
            return f"{self._spoken(paged[0])}, {paged[1]}"
        keys = _keys(inside, self.keys)
        items = list(keys or ())
        single = True
        for match in () if keys else _ITEMS.finditer(inside):
            ends = _ITEM_DASH.split(match.group())
            items.append(f" {self.wording.range_to} ".join(ends))
            single = single and len(ends) == 1
        if len(items) > 1:
            single = False
        noun = self.wording.reference if single else self.wording.references
        if len(items) == 1:
            return f"{noun} {items[0]}"
        mixed = None if keys else self._mixed_joins(inside, items)
        if mixed is not None:
            return f"{noun} {mixed}"
        last = self.wording.list_and
        for said in self.or_said.values():
            if re.search(rf"\s{re.escape(said)}\s", inside):
                last = f" {said} "  # a list joined by "or" (#622) or "bzw." (#2059)
        return f"{noun} {self.wording.list_comma.join(items[:-1])}{last}{items[-1]}"

    def _mixed_joins(self, inside: str, items: list[str]) -> str | None:
        """The items of a run that mixes "and" and "or" (or "oder" and "bzw.", #2059), each join
        word as printed and a comma elsewhere ("1, 2 and 3 or 4", #1255), or None for any other
        run."""
        joins = []
        for ahead, behind in itertools.pairwise(_ITEMS.finditer(inside)):
            gap = inside[ahead.end() : behind.start()].split()
            ors = [said for said in self.or_said.values() if said in gap]
            if self.words.and_word in gap:
                joins.append(self.wording.list_and)
            elif ors:
                joins.append(f" {ors[0]} ")
            else:
                joins.append(self.wording.list_comma)
        # "and" and "or", or "or" and "bzw." (#2059), or a join word before a comma (#2243);
        # a single join word only at the end ("1, 2 or 3") or a run of one join word alone
        # ("1 or 2 or 3") keeps the plain list reading
        comma = self.wording.list_comma
        words = set(joins) - {comma}
        if len(words) < 2 and not (comma in joins and any(join != comma for join in joins[:-1])):
            return None
        return items[0] + "".join(join + item for join, item in zip(joins, items[1:], strict=True))

    # author-year citations

    def _parts(self, text: str, node: _Bracket) -> list[tuple[int, int]] | None:
        """The ";"-parts of a bracket's text as spans; brackets inside are not split."""
        cuts = [node.open + 1]
        depth = 0
        for position in range(node.open + 1, node.close):
            char = text[position]
            if char in "([":
                depth += 1
            elif char in ")]":
                depth -= 1
            elif char == ";" and depth == 0:
                cuts.append(position)
        if not self.dated.search(text[node.open : node.close]):
            return None
        cuts.append(node.close)
        parts = []
        for number, (start, end) in enumerate(itertools.pairwise(cuts)):
            if number and not text[start + 1 : end].strip():
                continue  # an empty part: "(Jones, 2020; ; Smith, 2019)" lists two (#415)
            parts.append((start + (1 if number else 0), end))
        return self._split_after_brackets(text, parts)

    def _split_after_brackets(
        self, text: str, parts: list[tuple[int, int]]
    ) -> list[tuple[int, int]]:
        """Split a part at a comma right after a bracket when every piece is a citation.

        Hardt writes "(Khullar (2020), Zhang et al. (2019); ...)".
        """
        result = []
        for start, end in parts:
            if self._is_citation(text, (start, end)):
                result.append((start, end))
                continue
            pieces = []
            cursor = start
            depth = 0
            for position in range(start, end):
                char = text[position]
                if char in "([":
                    depth += 1
                elif char in ")]":
                    depth -= 1
                elif char == "," and depth == 0 and _before(text, position).rstrip().endswith(")"):
                    pieces.append((cursor, position))
                    cursor = position + 1
            pieces.append((cursor, end))
            if len(pieces) == 1:
                pieces = self._split_at_a_join(text, start, end)
            if len(pieces) > 1 and all(self._is_citation(text, piece) for piece in pieces):
                result += pieces
            else:
                result.append((start, end))
        return result

    def _split_at_a_join(self, text: str, start: int, end: int) -> list[tuple[int, int]]:
        """The part in two at a join word between two citations, each with its year: "see Smith
        2019, 45 and Lee 2020, 3" (#2857); else the part."""
        for join in re.finditer(rf"\s+(?:{self.words.and_word}|&)\s+", text[start:end]):
            pieces = [(start, start + join.start()), (start + join.end(), end)]
            if all(self._is_citation(text, piece) for piece in pieces):
                return pieces
        return [(start, end)]

    def _named(self, text: str, parts: list[tuple[int, int]] | None) -> list[tuple[int, int]]:
        """The parts that are citations. One that a join word opens ("; and Lee, 2018") is
        one only after a part that is one too, as the join word joins it to that part:
        "(RNNGs; and Dyer et al., 2016)" and "(see (Smith, 2019); and Jones, 2020)" keep "and
        Jones, 2020" as printed, as before #415 (#621; the "see" rule
        itself is #626)."""
        named = []
        previous = True  # the first part may open with one: "(e.g. ; and Lee, 2018)" (#415)
        for part in parts or ():
            # a note on the emphasis goes with the citation before it (#2857)
            noted = named and previous and self.emphasis.fullmatch(text, part[0], part[1])
            previous = bool(noted) or (
                self._is_citation(text, part)
                and (previous or self.joined_part.match(text, part[0], part[1]) is None)
            )
            if previous:
                named.append(part)
        return named

    def _reads_full_stop(self, text: str, end: int) -> bool:
        """True if the abbreviations step reads an abbreviation that ends at `end` with its
        full stop ("Kap." as "Kapitel"): a citation after it then leaves the full stop, or
        the sentence would lose its end ("Siehe Kap. (Müller, 2019). Dann", #227). Asked
        with the citations still in the text: that step's own readings ask where they go
        (#405)."""
        if not self.abbreviations_read:
            return False
        return ending_at(readings_of(BEFORE_CITATIONS, text, self.language), end) is not None

    def _is_citation(self, text: str, part: tuple[int, int]) -> bool:
        piece = text[part[0] : part[1]]
        if self.same.fullmatch(piece):
            return True
        match = self.part.match(piece)
        if match is None or not _no_period(piece):
            return False
        # an acronym is an author only right before ", 2020" ("(WHO, 2020)", not "BERT (") or
        # with a page after the year ("(WBGU 2011, S. 1)", #455); "(EU 2016)" stays as printed
        after = piece[match.end("authors") :]
        if self._dated_period(text, part, piece, match):
            return False
        acronym = after.lstrip().startswith(",") or self.page_after.search(after) is not None
        return self._names_ok(match.group("authors"), acronym)

    def _dated_period(
        self, text: str, part: tuple[int, int], piece: str, match: re.Match[str]
    ) -> bool:
        """True for a bracket that is only seasons, terms or the like and a year: "(Sommer
        2019)", "(Wintersemester 2019)", "(Ausgabe 2018)" (#483), "(Summer 2019)" (#588),
        "(Frühjahr und Sommer 2019)", "(Herbst/Winter 2019)", "(Stand März 2020)" (#595).
        Several of them date something with a comma before the year too, as months alone do
        ("(Spring and May, 2019)", "(Frühjahr und Sommer, 2019)", #1247); one alone with a
        comma still cites, as a name ("(Sommer, 2019)", #483). Several a comma joins cite as
        they did before #1284, as a list of names, and may date ("(Spring, May, 2019)")."""
        words = self._periods(match["authors"])
        if not words or piece[: match.start("authors")].strip():
            return False
        if _YEAR_NUMBER.fullmatch(piece, match.end("authors")):
            return True  # "(Winter 2021, 3)", "(Stand März 2020, 12)" stay as printed (#2846)
        listed = "," in match["authors"]
        opened, closed = text[part[0] - 1 : part[0]], text[part[1] : part[1] + 1]
        if (opened, closed) == ("[", "]") and not listed:
            # only a round bracket is asked about (#1653): a square one that may date, which
            # no citation style prints, stays as printed, as before #1307
            return True
        if (opened, closed) != ("(", ")"):
            return False
        after = match.end("authors")
        plain = _PLAIN_YEAR.fullmatch(piece, after) is not None
        comma = not plain and _COMMA_YEAR.fullmatch(piece, after) is not None
        if listed:
            return (plain or comma) and self._chosen(text, part, False)
        dated = plain or (comma and len(words) > 1)
        # months alone and a year are a date; a season, a term or a comma may be a name's
        # ("(Sommer, 2019)", "(Summer 2019)"), which only the sentence tells (#1653)
        if comma or (plain and any(word.lower() not in self.words.months for word in words)):
            return self._chosen(text, part, dated)
        return dated

    def _chosen(self, text: str, part: tuple[int, int], dated: bool) -> bool:
        """Whether a bracket that may cite or date dates: what is forced for it, else
        `dated`, the rule's own answer. The bracket is noted in `spots` by its place in the
        block's text, so it is found again in a later look, which reads a changed text."""
        if text is not self._look_text:
            return dated  # a text made up for one question: no place in the block
        at = part[0] - 1 if self._origin is None else self._origin(part[0] - 1)
        bracket = text[part[0] - 1 : part[1] + 1]
        if at is None or not self._block_text.startswith(bracket, at):
            return dated
        self.spots[at] = (self._glued_page(self._block_text, at + len(bracket)), dated)
        return self._forced.get(at, dated)

    def _periods(self, authors: str) -> list[str]:
        """The words when every word is a period word or a month, joined by `and_word` in
        any case, "&", a slash, a hyphen, an en dash, a space or a comma: "Sommer", "Frühjahr
        und Sommer", "Herbst/Winter", "Stand März" (#595), "Spring and May", "Spring &
        Summer", "Fall-Winter" (#925), "Spring, May" (#1284); none when a name is among them,
        which makes it a citation ("Summer & Lee")."""
        joins = rf"(?i:\s+{re.escape(self.words.and_word)}\s+)|\s*&\s*|\s*,\s*|[ \t]+|/|[-\u2013]"
        words = [word for word in re.split(joins, authors) if word]
        if not all(re.fullmatch(_WORD, word) for word in words):
            return []
        if all(
            word.lower() in self.words.periods or word.lower() in self.words.months
            for word in words
        ):
            return words
        return []

    def _names_ok(self, authors: str, acronym: bool) -> bool:
        return _names_cite(authors, self.words, self.not_names, acronym, self.language)

    def _part_authors(self, text: str, part: tuple[int, int]) -> tuple[int, int]:
        match = self.part.match(text[part[0] : part[1]])
        if match is None and (same := self.same.fullmatch(text, part[0], part[1])):
            return same.span("same")
        if match is None and self.emphasis.fullmatch(text, part[0], part[1]):
            return part
        if match is None:  # only called on parts the pattern matched
            raise ValueError(f"not a citation part: {text[part[0] : part[1]]!r}")
        return part[0] + match.start("authors"), part[0] + match.end("authors")

    def _names_before(self, text: str, position: int) -> str:
        """The name or "et al." right before a bracket of years, or "" if none."""
        before = self._as_said(text, position)
        if self._after_a_measure(before):
            return ""
        found = re.search(rf"({_LETTER}+-\n)?(\S+)\s*\Z", before)
        if not found:
            return ""
        word = self._past_a_prime(found.group(2), position - len(before) + found.end(2))
        others = self.others_end.search(before)
        if others:  # "Smith et al. (2019)"
            return _printed(before[others.start() :])
        joined = (found.group(1) or "").replace("-\n", "-") + word
        bare = re.sub(r"(?:[’']s?)\Z", "", joined)
        # as read: a soft hyphen or zero-width space hides no name ("Ft\u00adt (1998)"), as
        # the Unicode step drops it and a second run sees "Ftt (1998)" (#253)
        bare = "".join(c for c in bare if c not in INVISIBLE and c != SOFT_HYPHEN)
        if not (_is_name(bare) or re.fullmatch(r"[A-Z]{2,6}", bare)):
            return ""
        if self.language == "de" and bare in self.read_words:
            return ""  # "χ² (1998)" reads "Chi-Quadrat (1998)": no author's name
        if self.language == "de" and re.search(r"(?<!\w)[^\W\d_] Strich\s*\Z", before):
            return ""  # "x\u2032 (2019)", as a first run says it (#3052)
        if _is_label_word(bare, self.words.numbered) or bare in self.words.ref_words:
            # "Equation (2021)" numbers an equation, as "Eq. (2021)" does before the
            # abbreviations step reads it, so a second run decides the same (#627)
            return ""
        # "Sag and Hankamer (1984)": the reason names both authors
        pair = self.pair_end.search(before)
        if pair and _is_name(pair.group(1)):
            return _printed(pair.group())
        if names_no_author(before, self.language):
            return ""  # "the battle of Waterloo (1815)", "in Paris (1924)" (#2794)
        # "the Olympics (2016)": after an article the word names a thing, not an author
        # (D-448, #110); "et al." or a second author (above) still make it a citation
        article = re.search(r"(\S+)\s+\Z", before[: found.start()])
        if article and article.group(1).lower() in self.words.articles:
            return ""
        if self.words.name_leads is not None and not self._led_to_a_name(before[: found.start()]):
            return ""
        return joined

    def _past_a_prime(self, word: str, end: int) -> str:
        """`word`, which ends at `end`, from after a prime sign and a citation this run removed
        there: "R\u2032(Lee, 2019)Smith" is "R prime Smith" for a second run (#3030)."""
        if self._origin is None:
            return word
        for prime in _PRIME_BEFORE_A_NAME.finditer(word):
            at = end - len(word) + prime.end()
            here, before = self._origin(at), self._origin(at - 1)
            if here is not None and before is not None and here - before > 1:
                return word[prime.end() :]
        return word

    def _after_a_measure(self, before: str) -> bool:
        """True if `before` ends with a unit as the units step reads it after a number ("5
        degrees Celsius", "ein Kilogramm"): a bare year after a measurement is content
        (D-57, #1329)."""
        stripped = before.rstrip()
        if not stripped.endswith(self.measures):  # over a thousand, asked at once (#3022)
            return False
        for measure in self.measures:
            if not stripped.endswith(measure):
                continue
            head = stripped[: len(stripped) - len(measure)]
            if head[-1:].isalpha():
                continue  # "Smithmeter": part of a longer word; "5degrees" (of "5°C") is not
            if self.number_end.search(head.rstrip()):
                return not self._counts_nothing(head.rstrip())
        return False

    def _counts_nothing(self, head: str) -> bool:
        """True if the number `head` ends with is a label's, after a label word as the units
        step knows them ("Tabelle 2", "Abb.2"), or a four-digit year after a year word ("im
        Jahr 1687", "Mai 1.687"; "im Juli 35" counts), so it measures nothing (#1362). A
        second run may see that number in other words ("16 hundert 87"), but only where this
        run kept no bracket after it."""
        number = _NUMBER_END.search(head)
        if number is None:  # "ein": a one the units step says in words
            return False
        word = _WORD_END.search(head, max(0, number.start() - 64), number.start())
        if word is None:
            return False
        lowered = word.group(1).lower()
        if lowered in self.labels or _AFTER_INNER_STOP.sub("", lowered) in self.labels:
            return True
        return (
            _FOUR_DIGITS.fullmatch(number.group()) is not None
            and lowered.rstrip(".") in self.year_words
        )

    def _as_said(self, text: str, position: int) -> str:
        """The text just before `position` (`_before`), with what the units step reads as
        words right there in those words: a second run judges a bracket after "5 °C" or "4×"
        after "5 degrees Celsius" or "4 times", where "Celsius" is a name and "times" no
        maths sign, so this run does too (#1329)."""
        before = _before(text, position)
        if not self.units_read:
            return before
        end = position - (len(before) - len(before.rstrip()))
        reading = ending_at(readings_of("units", text, self.units_tag), end)
        if reading is None or reading.start < position - len(before):
            return before
        said = f"{text[position - len(before) : reading.start]}{reading.words.strip()}"
        return said + text[end:position]

    def _led_to_a_name(self, before: str) -> bool:
        """For a language that capitalises nouns: True if the words before a capital word
        lead to a name ("wie Müller", "von Anna Müller", a sentence start), not to a noun
        ("die neue Studie", "Die Olympischen Spiele")."""
        before = before[-_LOOK_BACK:]
        words = without_links(before, self.language).split()[-3:]  # a link is no word here
        while words and _is_name(words[-1]) and words[-1].lower() not in self.words.articles:
            words.pop()  # a first name or another capital word: "Anna Müller"
        if not words:
            return True
        head = before
        for _ in range(len(without_links(before, self.language).split()[-3:]) - len(words)):
            head = re.sub(r"\S+\s*\Z", "", head)
        if only_links_before(head, len(head), self.language):
            return True  # "https://x.org Müller (2019)" starts with the name once the link goes
        word = words[-1].lower()
        leads = self.words.name_leads or frozenset()
        if word in self.words.articles:
            return False
        if word in leads or not word[-1:].isalpha():
            return True  # "laut Müller", "(Müller", "Ergebnis: Müller"
        return not re.search(r"(?:e|en|er|es|em)\Z", word)  # "neue", "seiner", ...

    def _previous_word(self, text: str, position: int) -> str:
        """The word before a position, lower case, without brackets or a glued footnote mark."""
        words = _before(text, position).split()
        return re.sub(r"\A\W*\d*", "", words[-1]).lower() if words else ""

    def _before_object(self, text: str, word: str, end: int, inner: int | None = None) -> bool:
        """True if a citation that ends at `end` after the preposition `word` of `spans`
        stands before that preposition's own object (#1306): a number or a noun phrase after
        "between" ("between [3] 5 and 7 K", "between [3] the two layers") or one word that
        the span's partner follows at once ("between [3] ice and water"); after "from" only a
        number with "to" later ("from [3] 5 to 7 K"), as "From [3] we turn to" needs its
        citation. A pronoun, a verb or a longer phrase after it leaves it the object, the
        partner later in the clause or not: "Between [12] it lies and grows" (#2058), since a
        pronoun or verb cannot be told from an adjective without word classes and a needed
        citation is never dropped. A list of brackets that the partner joins from `inner` on
        is the object itself: "Between [1] and [3] the values differ"."""
        partner = dict(self.words.spans).get(word)
        if partner is None or not text[end : end + 1].isspace():
            return False
        if inner is not None and partner in text[inner:end].lower().split():
            return False
        clause = _CLAUSE.match(text, end)
        said = clause.group() if clause else ""
        words = [re.sub(r"\W+\Z", "", piece).lower() for piece in said.split()]
        if not words or not words[0]:
            return False
        number = _NUMBER_START.match(words[0]) is not None
        if word not in self.words.pair_words:
            return number and partner in words[1:]
        return number or words[0] in self.words.determiners or words[1:2] == [partner]

    def _interval_after_span(self, text: str, node: _Bracket, inside: str) -> bool:
        """True if the square bracket `node`, alone, holds two whole numbers, the smaller
        first, right after a preposition of both `spans` and `pair_words`: "between [1, 3]",
        "zwischen [1; 3]" is an interval, as "in [0, 1]" is, and stays as printed (#1306). In
        a list ("between [1, 2] and [3]") it cites, as before, and before the preposition's
        object it is an aside ("between [3, 4] 5 and 7 K"). A German comma with no space
        after it is a decimal comma ("[1,3]" holds one number): it cites as before."""
        if node.open in self._lists:
            return False
        pair = _TWO_NUMBERS.fullmatch(inside)
        if pair is None or int(pair["first"]) >= int(pair["last"]):
            return False
        if self.language == "de" and pair["mark"] == "," and not pair["space"]:
            return False
        word = self._previous_word(text, node.open)
        if word not in self.words.pair_words or word not in dict(self.words.spans):
            return False
        return not self._before_object(text, word, node.close + 1)

    def _noun_at(self, text: str, position: int) -> bool:
        """True if the word before a position makes an author-year citation there a noun:
        "in (Smith, 2019)", "extends (Lee, 2018)" (#1426)."""
        if self._previous_word(text, position) in self.words.nouns:
            return True
        before = _before(text, position)
        return (
            self.short_pointer.search(before) is not None
            or self._verb_object(before)
            or self._joined_to_a_named(text, position)
        )

    def _joined_to_a_named(self, text: str, position: int) -> bool:
        """True if a join word before a position ties it to a citation whose name the sentence
        says: "shown by Smith (2019) and (Jones, 2020)", whose "and" would hang (#2900)."""
        before = _before(text, position)
        joined = self.joined_after_years.search(before)
        return (
            joined is not None
            and self._years_only(joined["years"])
            and bool(self._names_before(text, position - len(before) + joined.start()))
        )

    def _noun_led(self, before: str) -> bool:
        """True if `before`, the text before a lowercase "reference" that a numeric citation
        follows, ends with a word that makes the citation needed and the noun its reading's
        own: "See", "in" (`noun_leads`), or a citing verb ("extends reference [12]", #1282)."""
        previous = before.split()[-1] if before.split() else ""
        word = re.sub(r"\A\W*\d*", "", previous).lower()
        return word in self.words.noun_leads or self._verb_object(before)

    def _verb_object(self, before: str) -> bool:
        """True if `before` ends with a citing verb or participle whose object (or German
        clause-initial V1 subject, "Zeigt [2], dass es geht?") a citation right after it is
        (#1426, #2623): not a German form at its clause's end, a participle, a modal or "zu"
        infinitive, a capitalised mid-clause noun ("Die Folgen [4]"), or a dependent clause's
        verb, after which a citation is an aside ("wurde bestätigt (Müller, 2018)")."""
        if _last_letters(before) not in self.verb_ends:
            return False  # most text before a citation: the clause need not be looked for
        starts = [match.start() for match in _CLAUSE_START.finditer(before)]
        opener = before[starts[-1]] if starts else ""
        clause = before[starts[-1] + 1 :] if starts else before
        raw = [re.sub(r"\A\W*\d*|\W*\Z", "", word) for word in clause.split()]
        words = [word.lower() for word in raw]
        if not words:
            return False
        rest = words[:-1]
        last = words[-1]
        # a German main clause after a dependent one opens with its verb too: "Da dies so ist,
        # folgt [2]" is no question
        if last in self.words.initial_verbs and not rest and opener != ",":
            return True
        subject = rest[-1:] and rest[-1] in self.words.verb_subjects
        if last in self.words.bare_verbs:
            if not rest:
                return opener != ","
            return bool(subject) and (len(rest) == 1 or rest[-2] in self.words.clause_leads)
        if last in self.words.participles:
            return not rest or rest[-1] in self.words.participle_leads
        if last not in self.words.verbs:
            return False
        if self.words.auxiliaries and rest and raw[-1][:1].isupper():
            return False  # German capitalised noun mid-clause: "Die Folgen [4]", "Der Nutzen [2]"
        if self.words.auxiliaries and rest and rest[-1] == "zu":
            return False  # German "zu"-infinitive at clause end: "um dies zu nutzen [2]"
        if any(word in self.words.auxiliaries for word in rest):
            return False
        if rest and rest[0] in self.words.dependent:
            return False
        relative = rest[:1] if not rest or rest[0] not in self.words.nouns else rest[1:2]
        return not (opener == "," and relative and relative[0] in self.words.relatives)

    def _spaced_at(self, at: int) -> bool:
        """True if a second run finds a space before `at` of this look's text (`spaced`)."""
        origin = at if self._origin is None else self._origin(at)
        return origin is not None and origin in self._spaced

    def _glued_page(self, text: str, end: int) -> int:
        """The end of a page bracket glued to a citation ("(2022)[p. 8]"), or `end`."""
        page = self.glued_page.match(text, end)
        return page.end() if page else end

    def _is_subject(self, text: str, start: int, end: int) -> bool:
        """True if the citation starts a sentence, a bracket or a clause after ";" (#2151),
        maybe after only links the links step removes (#2017), and a lower-case word follows,
        not only such links ("(Smith, 2019) https://x.org", #1493), after a comma word, an
        opening phrase or a conjunction one that can be its verb ("however, [2] disagrees",
        #2580, "while [1] uses", #2597), where German ends the clause with the verb any word
        that is no other subject ("weil [1] Rauschen nutzt"); or if it is a whole heading, which
        removed would leave its section with no name (#1281)."""
        if self._whole_heading:
            return True
        lower = _LOWER_NEXT.match(text, end) is not None
        following = self._next_word(text, end)
        # the cheap tests first: a deep nest asks this of every bracket
        if not (lower or following) or self._only_links_after(text, end):
            return False
        if lower and self._opens_clause(text, start):
            return True
        if self.words.own_subjects and (
            self._after_conjunction(text, start) == "opens"
            or self._after_opening(text, start) == "opens"
        ):
            return (
                following is not None
                and len(following[1]) > 1
                and following[1] not in self.words.own_subjects
            )
        return self._can_be_verb(text, end) and self._starts_clause(text, start)

    def _can_be_verb(self, text: str, end: int, depth: int = 0) -> bool:
        """True if a lower-case word follows `end` that is not one of `no_verbs` nor a symbol of
        one letter ("[4] x is"), maybe after an adverb phrase ("[2] disagrees", "[2] in turn
        shows", #2580, #2591), or after "and"/"or" ("und"/"oder") plus a narrative citation
        ("If [1] and Smith (2019) agree", #2617)."""
        following = self._next_word(text, end)
        if following is None or self._only_links_after(text, end):
            return False
        if depth < 4 and following[1] in (self.words.and_word, self.words.or_word):
            cited_end = self._narrative_citation_after(text, following.end(1))
            if cited_end is not None:
                return self._can_be_verb(text, cited_end, depth + 1)
        if following[1] in self.words.no_verbs:
            adverb = self.adverb_next.match(text, following.start(1))
            following = None if adverb is None else _NEXT_WORD.match(text, adverb.end())
        return (
            following is not None
            and _LOWER.match(following[1]) is not None
            and len(following[1]) > 1
            and following[1] not in self.words.no_verbs
        )

    def _narrative_citation_after(self, text: str, after_join: int) -> int | None:
        """End position of a narrative citation ("Smith (2019)", "Smith et al. (2019)",
        "Müller (2019)") standing right after "and"/"or" at `after_join`, or None (#2617)."""
        limit = min(len(text), after_join + 80)
        opening = text.find("(", after_join, limit)
        if opening < 0:
            return None
        between = text[after_join:opening]
        if not between or not between[0].isspace() or re.search(r"[;!?()\[\]\n]", between):
            return None
        words = between.strip().split()
        if not words or len(words) > 6:
            return None
        for raw_word in words:
            bare = raw_word.rstrip(",.")
            low = raw_word.lower().rstrip(",")
            if (
                _is_name(bare)
                or re.fullmatch(r"[A-Z]{2,6}", bare)
                or low in self.words.particles
                or low in self.words.other_words
                or raw_word.lower() in self.words.other_words
                or re.fullmatch(self.words.joins, low, re.IGNORECASE)
            ):
                continue
            return None
        close = text.find(")", opening + 1, min(len(text), opening + 60))
        if close < 0:
            return None
        inside = text[opening + 1 : close]
        if "(" in inside or not self._years_only(inside) or not _no_period(inside):
            return None
        if not self._names_before(text, opening):
            return None
        return self._glued_page(text, close + 1)

    def _next_word(self, text: str, end: int) -> re.Match[str] | None:
        """The word after a space at `end`, past the links that the links step removes there:
        "and" in "[2] https://x.org and" (#2597)."""
        after = _SPACE.match(text, end)
        if after is None:
            return None
        past = self._past_links(end)
        if past == end:
            past = self._past_links(after.end())
        return _FIRST_WORD.match(text, past)

    def _starts_clause(self, text: str, position: int) -> bool:
        """True if `position` starts a sentence, a round bracket or a clause after ";", maybe
        after a comma word ("however,", #2580), an opening phrase ("In 2019,", #2591) or a
        conjunction ("while", #2597)."""
        return (
            self._opens_clause(text, position)
            or self._after_opening(text, position) is not None
            or self._after_conjunction(text, position) is not None
        )

    def _opens_clause(self, text: str, position: int) -> bool:
        before = _before(text, position).rstrip()
        return self._starts_past_links(text, position) or before.endswith(("(", ";"))

    def _after_conjunction(self, text: str, position: int, *, spaced: bool = True) -> str | None:
        """What a conjunction right before `position` does there: "opens" for one that opens a
        clause ("While", "dass"), "joins" for one that joins it to the clause before, after a
        comma or at a clause's start (", but", "But"); None for no such word (#2597). Without
        `spaced`, also matches right before a comma ("that, in 2019,", #2617)."""
        before = _before(text, position)
        # the space before, or the one a removal here took along, as in `_after_opening`
        if spaced and not (before[-1:].isspace() or text[position : position + 1].isspace()):
            return None
        match = self.conjunction.search(before)
        if match is None:
            return None
        if match["opens"] is not None:
            return "opens"
        ahead = before[: match.start()]
        joins = ahead.rstrip().endswith(",") or self._opens_clause(
            text, position - len(before) + match.start()
        )
        return "joins" if joins else None

    def _after_opening(self, text: str, position: int) -> str | None:
        """What a comma word or opening phrase with a comma and a space before `position` opens
        ("opens", "clause", or None): a citation glued to the comma belongs to the words before
        it, as papers print it that cite after the punctuation ("Recently,[2] many", #2591)."""
        before = text[max(0, position - _LOOK_BACK) : position]
        words = before.rstrip()
        if not (
            words.endswith(",")
            # the space before, or the one a removal here took along: "However, (see [1]) [2]"
            and (len(words) < len(before) or text[position : position + 1].isspace())
        ):
            return None
        return self._phrase_opens(text, position - len(before) + len(words) - 1)

    def _phrase_opens(self, text: str, end: int) -> str | None:
        """What an opening phrase before `end` opens, or None: "opens" if it stands right after
        a clause-opening conjunction ("We know that in 2019,", "It is known that, in 2019,",
        #2617), "clause" if it opens a clause at a sentence start, "(", ";", after a citation or
        after a joining conjunction ("However", "In their work", "In contrast to [1]", #2591).
        Of a phrase with commas ("However, in May, 2019") each part is one too, or the rest of a
        name or a date; any other part may hold the clause's own subject ("In the model, the
        noise")."""
        before = self._hidden(_before(text, end))
        offset = end - len(before)
        for _ in range(_PHRASE_PARTS):
            comma = before.rfind(",")
            part = before[comma + 1 :]
            opened = False
            for match in self.opening.finditer(part):
                phrase = part[match.start() :]
                at = comma + 1 + match.start()
                if _PHRASE_STOP.search(phrase) or any(
                    self._starts_sentence(phrase, stop.end())
                    for stop in _FULL_STOP.finditer(phrase)
                ):
                    continue
                if self._opens_clause(text, offset + at) or self._after_citation(before[:at]):
                    return "clause"
                conj = self._after_conjunction(text, offset + at)
                if conj is not None:
                    return "opens" if conj == "opens" else "clause"
                opened = opened or not part[: match.start()].strip()
            if comma < 0:
                return None
            if opened:
                conj = self._after_conjunction(text, offset + comma, spaced=False)
                if conj is not None:
                    return "opens" if conj == "opens" else "clause"
            before = before[:comma]
            last = before.split()[-1:]
            if not opened and not (
                _NAME_PART.match(part) and last and last[0][0].isupper() and "," not in last[0]
            ):
                return None
        return None

    def _hidden(self, before: str) -> str:
        """`before` with each run of its brackets as null characters, so that what they hold,
        and a comma between two, is no part of the sentence."""
        for _ in range(3):  # a bracket in a bracket in a bracket
            before, count = _INNERMOST.subn(lambda found: "\0" * len(found.group()), before)
            if not count:
                break
        return self.hidden_run.sub(lambda run: "\0" * len(run.group()), before)

    def _after_citation(self, before: str) -> bool:
        """True if `before`, as `_hidden` leaves it, ends with a sentence's end and brackets
        after it: "It holds.[1] In 2019" (#2591)."""
        words = before.rstrip()
        stop = words.rstrip("\0 ")
        return len(stop) < len(words) and self._starts_sentence(f"{stop} ", len(stop) + 1)

    def _only_brackets(self, text: str, roots: list[_Bracket]) -> bool:
        """True if `text` holds only the brackets `roots` and what joins a run of them: a
        heading made of citations names its section by them, so they are not asides (#1281);
        one that holds a word of its own ("2 Results [3]") keeps its rule."""
        if not roots or text[: roots[0].open].strip():
            return False
        for ahead, node in itertools.pairwise(roots):
            gap = text[ahead.close + 1 : node.open]
            if gap.strip() and not self.printed_gap.fullmatch(gap):
                return False
        return _HEADING_END.match(text, roots[-1].close + 1) is not None

    def _starts_past_links(self, text: str, position: int) -> bool:
        """True if `position` starts a sentence once the links step's removals are gone: a
        second run sees only what follows them there ("It holds. (see https://x.org) [12]
        showed it.", #2017)."""
        return self._starts_sentence(text, position) or self._only_links_before(text, position)

    def _starts_sentence(self, text: str, position: int) -> bool:
        """True at the start of the block or after a sentence end, but not after an
        abbreviation ("cf. [4]", "Eq. [3]", "et al. (2019)")."""
        window = max(0, position - _LOOK_BACK)
        before = text[window:position]
        stripped = before.rstrip()
        if not stripped:
            return window == 0
        if len(stripped) == len(before):
            return False
        core = stripped.rstrip("\"'”’)]")
        if not core or core[-1] not in ".!?":
            return False
        if core[-1] == ".":
            word = core.split()[-1].lstrip("\"'([{“‘").lower()
            if word in self.abbreviations:
                return False
        return True

    def _subject(
        self,
        text: str,
        node: _Bracket,
        names: list[tuple[int, int]],
        end: int,
        role: str,
        joins: list[str] | None = None,
    ) -> list[_Found]:
        """A citation the sentence needs ("(Dasigi et al., 2019) note", "such as (Qin et al.,
        2022) could"): keep its names (spans of `text`), remove the rest (TP-04); `joins`,
        one before each later name, in place of the list's commas and "and"."""
        if end - node.open > _MAX_BRACKET + 2:
            # a deep nest, decided inner first (D-588): its ends name it (as in `_removed`)
            printed = (
                f"{_printed(text[node.open : node.open + 60])} … {_printed(text[end - 60 : end])}"
            )
        else:
            printed = _printed(text[node.open : end])
        reason = f'citation "{printed}" {role}: only its names are read (TP-04)'
        found: list[_Found] = [(node.open, names[0][0], EditKind.REMOVE, "", reason)]
        for number in range(1, len(names)):
            join = self.wording.list_and if number == len(names) - 1 else self.wording.list_comma
            if joins is not None:
                join = joins[number - 1]
            found.append((names[number - 1][1], names[number][0], EditKind.REPLACE, join, reason))
        found.append((names[-1][1], end, EditKind.REMOVE, "", reason))
        return [item for item in found if item[0] < item[1]]

    def _mixed(
        self, text: str, node: _Bracket, parts: list[tuple[int, int]], cited: list[bool]
    ) -> list[_Found]:
        """In a bracket that also holds other text only the citation parts go."""
        found: list[_Found] = []
        number = 0
        while number < len(parts):
            if not cited[number]:
                number += 1
                continue
            last = number
            while last + 1 < len(parts) and cited[last + 1]:
                last += 1
            if number > 0:  # from the ";" before the run to the run's end
                start = parts[number][0] - 1
                end = parts[last][1]
            else:  # at the opening bracket: up to the next kept part, its ";" included
                start = parts[number][0]
                end = parts[last + 1][0]
                while end < parts[last + 1][1] and text[end].isspace():
                    end += 1
                while start < end and text[start].isspace():
                    start += 1
            printed = _printed(text[parts[number][0] : parts[last][1]])
            reason = f'citation "{printed}" is not read; the rest of the brackets stays (TP-03)'
            found.append((start, end, EditKind.REMOVE, "", reason))
            number = last + 1
        return found

    def _removed(self, text: str, start: int, end: int, what: str) -> _Found:
        if end - start > _MAX_BRACKET + 2:
            # a nest longer than any bracket the step parses, decided inner first (D-588):
            # its ends name it, so a deep nest costs linear time
            printed = f"{_printed(text[start : start + 60])} … {_printed(text[end - 60 : end])}"
        else:
            printed = _printed(text[start:end])
        reason = f'{what} "{printed}" is not read (TP-03)'
        start, end = self._with_space(text, start, end)
        return (start, end, EditKind.REMOVE, "", reason)

    def _with_space(self, text: str, start: int, end: int) -> tuple[int, int]:
        """Take the white space before the removal along, or after it at the start of a block.

        At the start of a sentence the punctuation after it goes instead: "It holds. (Smith,
        2019). Then" reads "It holds. Then", not "It holds.. Then".
        """
        spaced_start, spaced_end = self._with_space_around(text, start, end)
        kept = spaced_end
        while kept > end and text[kept - 1].isspace():
            kept -= 1
        if kept < spaced_end and self._sign_after(text, kept):
            # "[1] < 3x", "[1]. < 3": the English statistics step's reading of the sign takes
            # the white space before it, and would be set aside if the removal took it too; a
            # second run, where the sign starts the block, reads it (#1010, #1034)
            return spaced_start, kept
        return spaced_start, spaced_end

    def _sign_after(self, text: str, end: int) -> bool:
        """True if a sign the English statistics step reads starts after the white space at
        `end`; "=" needs a word before it there, so a second run leaves it as the first."""
        if self.language == "de":
            return False
        after = _SPACE.match(text, end)
        return after is not None and text[after.end() : after.end() + 1] in self.signs_read_alone

    def _only_links_before(self, text: str, position: int) -> bool:
        # a link that is read is part of its sentence (#1493)
        if self.links_read:
            return False
        return only_links_before(text, position, self.language)

    def _only_links_after(self, text: str, position: int) -> bool:
        if self.links_read:
            return False
        return only_links_after(text, position, self.language)

    def _with_space_around(self, text: str, start: int, end: int) -> tuple[int, int]:
        if self._starts_sentence(text, start) or self._only_links_before(text, start):
            punctuation = _AFTER_START.match(text, end)
            if punctuation and self._only_links_after(text, end):
                return start, end  # the links' removal takes the punctuation before them
            if punctuation:
                stop = punctuation.end()
                if text[stop - 1].isspace() and self._only_links_after(text, stop):
                    # "(Müller, o. J.). https://x.org)": the link takes the space before it
                    stop = end + len(punctuation.group().rstrip())
                return start, stop
            # the white space before belongs to the sentence before, which another step may
            # have removed with it ("https://x.org. [1; 3],1", #101): take the space after
            if start > 0:
                after = _SPACE.match(text, end)
                return start, after.end() if after else end
        if start > 0 and text[start - 1].isspace() and self._glued_word(text, end):
            # "Text (Smith, 2019)Lee" reads "Text Lee", not "TextLee"; "Text
            # [1](https://a.org)Smith" too, once the links step took the link (#629)
            return start, end
        return _with_space(text, start, end)

    def _past_links(self, position: int) -> int:
        """`position` past the removed links that start there, one after another. A look past
        the removed identifiers can see a link's span come out empty, its end at its own start
        ("(Sh 2019)http://x (27794)"): such a span ends the walk, and no end is visited twice,
        so the walk always returns (#1509)."""
        seen: set[int] = set()
        while not self.links_read and position in self._link_ends and position not in seen:
            seen.add(position)
            position = self._link_ends[position]
        return position

    def _before_links(self, position: int, floor: int) -> int:
        """`position` before the removed links that end there and start at `floor` or later,
        one after another; as `_past_links`, an empty span ends the walk (#1509)."""
        seen: set[int] = set()
        while (
            not self.links_read
            and position in self._link_starts
            and self._link_starts[position] >= floor
            and position not in seen
        ):
            seen.add(position)
            position = self._link_starts[position]
        return position

    def _said_as_a_word(self, text: str, position: int) -> bool:
        """True if the units step reads the number at `position` as a word: German "[1]1 kg"
        is "[1]ein Kilogramm" after a first run, whose "[1]" a second run removes before the
        glued word, so this run removes it too (#1032). Asked by the units step, it cannot
        ask that step back ("[2]3x(Smith, 2019)", #1329): there it is False."""
        if not self.units_read:
            return False
        found = first_from(readings_of("units", text, self.units_tag), position)
        return found is not None and found.start == position and found.words[:1].isalpha()

    def _glued_word(self, text: str, position: int) -> bool:
        """True if a word stands right at `position`, past the removed links that start there,
        or a square bracket glued to a number, which goes before a number said as a word and
        stays before any other: "(Müller, 2019)[2]1 K" reads "ein Kelvin" after the space
        before it (#1232), "(Müller, 2019)[2]2 K" "[2]2 Kelvin" (#1283)."""
        position = self._past_links(position)
        square = _SQUARE.match(text, position)
        if square is not None and _NUMBER_GLUED_AFTER.match(text, square.end()):
            return True
        return text[position : position + 1].isalnum()


_IDENTIFIER_REASON = "identifier"  # how an identifier's removal starts its reason
_LEAD_WORDS_REASON = "bracket of lead words"  # how a pointer to nothing starts its reason


def _pairs(roots: list[_Bracket]) -> dict[int, int]:
    """Each matched bracket's opening mapped to its closing, and its closing to its opening."""
    pairs, stack = {}, list(roots)
    while stack:
        node = stack.pop()
        pairs[node.open], pairs[node.close] = node.close, node.open
        stack += node.children
    return pairs


def _starting_at(item: _Found, start: int) -> _Found:
    """The found mark `item`, starting at `start`."""
    _start, end, kind, replacement, reason = item
    return start, end, kind, replacement, reason


def _ending_at(item: _Found, end: int) -> _Found:
    """The found mark `item`, ending at `end`."""
    start, _end, kind, replacement, reason = item
    return start, end, kind, replacement, reason


def _kept_form(text: str, item: _RunItem) -> str:
    """A bracket of `item.kept` as it reads, its aside citation gone (#2016)."""
    read, cursor = [], item.start
    for start, end, _, said, *_ in sorted(item.kept):
        read += [text[cursor:start], said]
        cursor = end
    return "".join([*read, text[cursor : item.end]])


def _keeps_text(found: list[_Found], node: _Bracket) -> bool:
    """True if `found` are edits of the bracket that keep some of its text (its names)."""
    return bool(found) and not (
        len(found) == 1 and found[0][0] <= node.open and node.close < found[0][1]
    )


def _adjacent(text: str, end: int, position: int) -> bool:
    """True if only white space stands between `end` and `position`."""
    return end <= position and not text[end:position].strip()


def _phrase(words: str) -> str:
    """A pattern for printed words, any white space between them: "als auch" (#1401)."""
    return re.escape(words).replace(r"\ ", r"\s+")


def _before_removals(
    text: str, position: int, found: Sequence[_Found], runs: dict[int, int]
) -> int:
    """`position` moved back over the removals right before it that this look already
    made: "Lee (2019a) (2019b)" judges "(2019b)" after "Lee", as a second run sees it, so a
    row of year brackets goes in one look (#308, D-577). `found` holds the edits of the
    brackets before, in text order; `runs` remembers where a run of removals that ends at a
    position starts, so a long row costs linear time."""
    passed = []
    for start, end, kind, *_ in reversed(found):
        if end > position:
            continue
        if kind is not EditKind.REMOVE or text[end:position].strip():
            break
        passed.append(end)
        if end in runs:
            position = runs[end]
            break
        position = start
    for end in passed:
        runs[end] = position
    return position


def _cut_inside(cuts: Sequence[int], node: _Bracket) -> bool:
    """True if a removed identifier stood inside the bracket (`cuts` are sorted)."""
    at = bisect.bisect_right(cuts, node.open)
    return at < len(cuts) and cuts[at] <= node.close


def _without(text: str, gone: Sequence[tuple[int, int]]) -> tuple[str, _Cuts]:
    """The text without the removed spans (sorted, apart), and where the removals stood in
    it."""
    pieces, at, total, starts, cursor = [], [], [], [], 0
    for start, end in gone:
        pieces.append(text[cursor:start])
        starts.append(start)
        at.append(start - (total[-1] if total else 0))
        total.append((total[-1] if total else 0) + end - start)
        cursor = end
    pieces.append(text[cursor:])
    return "".join(pieces), _Cuts(at, total, starts)


class _Read:
    """A bracket as read once its inner edits are made, with the look-back before it: a
    removal is one space, a reading is written in (padded to its span if shorter; each piece
    keeps its own place, so a longer one shifts nothing). Built from the bracket's own
    text, so a nest of any depth costs linear time (D-588)."""

    def __init__(self) -> None:
        self.text = ""
        self.open = 0  # the opening bracket in `text`
        self.close = 0  # the closing bracket in `text`
        self.starts: list[int] = []  # where each piece starts in `text`
        self.origins: list[int] = []  # ... and in the printed text
        self.removals: list[tuple[int, int, int]] = []  # printed start, end; place in `text`

    @classmethod
    def of(cls, text: str, node: _Bracket, edits: list[_Found]) -> _Read | None:
        read, pieces = cls(), []
        cursor = max(0, node.open - _LOOK_BACK)
        size = 0
        for start, end, _kind, replacement, _reason in edits:
            if start < cursor:
                return None  # an edit that starts before the look-back: not read here
            edited = replacement.ljust(end - start) if replacement else " "
            for origin, piece in ((cursor, text[cursor:start]), (start, edited)):
                if origin == start and piece is edited and not replacement:
                    read.removals.append((start, end, size))
                read.starts.append(size)
                read.origins.append(origin)
                pieces.append(piece)
                size += len(piece)
            cursor = end
        read.starts.append(size)
        read.origins.append(cursor)
        pieces.append(text[cursor : node.close + 1])
        read.text = "".join(pieces)
        read.open = node.open - max(0, node.open - _LOOK_BACK)
        read.close = len(read.text) - 1
        if read.close - read.open - 1 > _MAX_BRACKET:
            return None
        return read

    def printed(self, position: int) -> int:
        """A position of `text` in the printed text (a removal's space: its start)."""
        piece = bisect.bisect_right(self.starts, position) - 1
        return self.origins[piece] + position - self.starts[piece]

    def blank(self, start: int, end: int) -> None:
        self.text = self.text[:start] + " " * (end - start) + self.text[end:]


class _Rewrite:
    """A text with edits made (sorted, apart: start, end, replacement), and how a position in
    it maps back to the printed text."""

    def __init__(self, printed: str, edits: list[tuple[int, int, str]]) -> None:
        pieces, cursor, shift = [], 0, 0
        self.at: list[int] = []  # where each edit's reading starts in the new text
        self.size: list[int] = []  # how long the reading is
        self.span: list[tuple[int, int]] = []  # the printed span it replaces
        self.text: str | None = None
        for start, end, replacement in edits:
            if start < cursor:
                return  # overlapping edits: no text
            pieces += [printed[cursor:start], replacement]
            self.at.append(start - shift)
            self.size.append(len(replacement))
            self.span.append((start, end))
            shift += end - start - len(replacement)
            cursor = end
        pieces.append(printed[cursor:])
        self.text = "".join(pieces)

    def printed(self, position: int, start: bool) -> int | None:
        """A position of the new text in the printed text; None inside a reading. An edit's
        start next to a removal lands after it, its end before it, so no edit holds part of
        one; next to a reading, outside it."""
        low = bisect.bisect_left(self.at, position)
        high = bisect.bisect_right(self.at, position)
        if low and self.at[low - 1] + self.size[low - 1] > position:
            return None  # inside the reading of an earlier edit
        before = position
        if low:
            end = self.span[low - 1][1]
            before = position + end - (self.at[low - 1] + self.size[low - 1])
        if not start or high == low:
            return before
        last = high - 1  # the edits that start here: removals, then maybe a reading
        return self.span[last][0] if self.size[last] else self.span[last][1]


_OPENS = {"(": ")", "[": "]"}
_SHELL_YEAR = re.compile(rf"\s+{_YEAR}\s*[)\]]")
_YEAR_ONLY = re.compile(rf"\s*{_YEAR}\s*")  # a year shell's inside once its citations go


def _shells(text: str, found: list[_Found]) -> list[_Found]:
    """Removals that leave nothing but the brackets around them take those brackets along,
    however many: "((((Müller 2019))))" goes whole in one look, as a second run would remove
    the empty brackets, and a nest deeper than the bracket cap costs no look per cap's depth
    (D-588). Only brackets and white space: a removal that keeps names ("(" of "(Smith,
    2019)" read "Smith") stands next to them, so it never meets an empty bracket. A bracket
    that holds the removal and a year after it is a year shell and goes too (#339)."""
    result: list[_Found] = []
    for number, (start, end, kind, replacement, reason) in enumerate(found):
        if kind is EditKind.REMOVE:
            low = result[-1][1] if result else 0
            high = found[number + 1][0] if number + 1 < len(found) else len(text)
            first, last = start, end
            while True:
                left, right = first, last
                while left > low and text[left - 1].isspace():
                    left -= 1
                while right < high and text[right].isspace():
                    right += 1
                if left > low and right < high and _OPENS.get(text[left - 1]) == text[right]:
                    first, last = left - 1, right + 1
                    continue
                # a year shell: "((Smith, 2019) 2020)" is "( 2020)" once the citation goes,
                # a bare year in brackets, so it goes with it, however deep (#339, D-605)
                shell = _SHELL_YEAR.match(text, last, high) if left > low else None
                if shell and _OPENS.get(text[left - 1]) == text[shell.end() - 1 : shell.end()]:
                    first, last = left - 1, shell.end()
                else:
                    break
            start, end = first, last
        result.append((start, end, kind, replacement, reason))
    return result


def _unsettled_as_printed(text: str, found: list[_Found], later: list[_Found]) -> list[_Found]:
    """The edits of the last look, but none in an outermost bracket where the two last looks
    differ: the work budget ran out before it settled, so it stays as printed (D-599)."""
    roots = brackets(text)
    opens = [root.open for root in roots]
    regions = []
    for start, end, *_ in sorted(set(found) ^ set(later)):
        low, high = start, max(end, start + 1)
        first = bisect.bisect_right(opens, start) - 1
        if first >= 0 and roots[first].close >= start:
            low = roots[first].open
        last = bisect.bisect_left(opens, high) - 1
        if last >= 0 and roots[last].close >= start:
            high = max(high, roots[last].close + 1)
        regions.append((low, high))
    regions = _joined(sorted(regions))
    lows = [low for low, _ in regions]
    kept = []
    for edit in later:
        at = bisect.bisect_right(lows, max(edit[0], edit[1] - 1)) - 1
        if at < 0 or regions[at][1] <= edit[0]:
            kept.append(edit)
    return kept


def _joined(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Sorted spans with the ones that touch or overlap joined."""
    result: list[tuple[int, int]] = []
    for start, end in spans:
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(result[-1][1], end))
        elif start < end:
            result.append((start, end))
    return result


def _around(links: list[tuple[int, int]], start: int, end: int) -> list[tuple[int, int]]:
    """The span from `start` to `end` without the (sorted) link spans inside it."""
    pieces, cursor = [], start
    at = bisect.bisect_left(links, (start, start))
    while at < len(links) and links[at][0] < end:
        if links[at][1] <= end:
            if cursor < links[at][0]:
                pieces.append((cursor, links[at][0]))
            cursor = max(cursor, links[at][1])
        at += 1
    if cursor < end:
        pieces.append((cursor, end))
    return pieces


def _merged(earlier: list[_Found], later: list[_Found]) -> list[_Found]:
    """The edits of two looks: a later edit wins and takes along the earlier ones inside it
    (both lists sorted, each without overlaps). A later edit never crosses an earlier one nor
    lies inside it: `_Rewrite.printed` puts its ends outside every removal and drops an edit
    that ends inside a reading (#330)."""
    ends = [end for _, end, *_ in earlier]
    inside = set()
    for start, end, *_ in later:
        at = bisect.bisect_right(ends, start)
        while at < len(earlier) and earlier[at][0] < end:
            inside.add(at)
            at += 1
    return sorted([edit for k, edit in enumerate(earlier) if k not in inside] + later)


@dataclass
class _Cuts:
    """Where removals stood in the text without them, and how much was removed up to and
    including each one."""

    at: list[int]
    total: list[int]
    starts: list[int]  # where each removal starts in the printed text

    def printed(self, position: int, start: bool) -> int:
        """A position in the text without removals as one in the printed text: an edit's
        start at a removal's place lands after it, its end before it, so no edit holds part
        of one."""
        index = (bisect.bisect_right if start else bisect.bisect_left)(self.at, position)
        return position + (self.total[index - 1] if index else 0)

    def read(self, position: int) -> int:
        """A printed position outside the removals as one in the text without them."""
        index = bisect.bisect_right(self.starts, position)
        return position - (self.total[index - 1] if index else 0)


def _covered(edits: list[_Found] | None, handled: list[_Found]) -> bool:
    """True if every edit is one of `handled` or lies inside one of them."""
    return bool(edits) and all(
        edit in handled or any(start <= edit[0] and edit[1] <= end for start, end, *_ in handled)
        for edit in edits or ()
    )


def _clear_of_links(text: str, found: list[_Found], links: list[tuple[int, int]]) -> list[_Found]:
    """Removals that leave to the links step the white space and punctuation its removals
    take: "https://x.org, (Smith, 2020)." or "(Smith, 2020), https://x.org." would otherwise
    have the citation's removal set aside, and a second run remove it (#101).

    An edit that still overlaps a link's span is left out: the links step runs first, so
    its edit would be set aside anyway, and the next look must see the text as a second run
    does, with the link gone and the citation still there. "Lee (see https://x.org/a(b)(Smith,
    2019)": the link takes "(Smith," and the next look reads "Lee (2019)" (D-630)."""
    if not links:
        return found
    starts = [start for start, _ in links]
    result = []
    for start, end, kind, replacement, reason in found:
        if kind is EditKind.REMOVE:
            at = bisect.bisect_right(starts, start) - 1
            if at >= 0 and start < links[at][1] and _UNREAD.fullmatch(text, start, links[at][1]):
                start = links[at][1]
            at = bisect.bisect_left(starts, end) - 1
            if (
                at >= 0
                and start <= links[at][0] < end <= links[at][1]
                and _UNREAD.fullmatch(text, links[at][0], end)
            ):
                end = links[at][0]
        at = bisect.bisect_left(starts, end) - 1
        if start < end and (at < 0 or links[at][1] <= start):
            result.append((start, end, kind, replacement, reason))
    return result


def _keys(inside: str, listed: frozenset[str]) -> list[str] | None:
    """The alphanumeric keys a square bracket holds ("MH17, Fa14"), or None if it holds
    anything else, a look-alike ("PM10") or a key no entry of the document prints (#254,
    D-646; #377)."""
    if not _KEYS.match(inside):
        return None
    keys = _KEY_ITEMS.findall(inside)
    if any(key in KEY_LOOK_ALIKES or key not in listed for key in keys):
        return None
    return keys


# an entry's label at a line's start and its first author: "[MH17] Maass, M.: …", "[Knu84] D.
# Knuth. …" (#254, #377); a sentence that starts with a key ("[MH17] zeigen
# das.") is no entry, or a second run would find its own key listed
_KEY_ENTRY = re.compile(
    rf"^\[({_KEY})\][ \t]+(?:[A-Z]\.(?:\s?-?[A-Z]\.)*\s?[A-Z][^\W\d_]|[A-Z][^\W\d_]+,\s[A-Z]\.)",
    re.MULTILINE,
)


def citation_removals(
    read: str, links: Sequence[tuple[int, int]], language: str = "en", editions: bool = False
) -> list[tuple[int, int]]:
    """Where this step removes text in a paragraph holding `read` alone, in order, `links`
    the spans the links step removes there: the rules of the citation guess, judged without
    the units step's readings, which ask the guess in turn (`readings.Unread.CITATION_GUESS`,
    #1510). The module reads the guess's text and puts these spans back on it. Keys are
    judged as if no reference list printed them. `editions` is the document's edition signal
    (`edition_signal`), where the asker knows the document."""
    # a text that cites two editions itself shows the signal its document has, so its
    # citations of them go here as they go in the step (#1414); the signal may stand in
    # another block, which only an asker with the document knows (#2094)
    editions = editions or _edition_pair_in_brackets(read)
    rules = _Rules(language, units_read=False, editions=editions)
    return [
        (start, end)
        for start, end, kind, *_ in rules.block(read, list(links))
        if kind is EditKind.REMOVE
    ]


def listed_keys(document: Document) -> frozenset[str]:
    """The keys the document prints as entry labels at a line's start, in any block."""
    return frozenset(
        match.group(1) for block in document.blocks for match in _KEY_ENTRY.finditer(block.text)
    )


def _is_name(word: str) -> bool:
    """A word that can be (part of) an author's name: capital first, then lower case.

    Every capital letter must be followed by a lower-case letter ("McKinney", "DeepMind"),
    so "CoNLL" and "BERT" are not names; after a hyphen a lower-case part is allowed
    ("Spe-nader", "Pastor-Serrano").
    """
    if not word or not word[0].isupper():
        return False
    for number, segment in enumerate(re.split(r"[-’']", word)):
        if not segment:
            return False
        letters = [char for char in segment if not "̀" <= char <= "ͯ"]
        if not all(char.isalpha() for char in letters):
            return False
        if number == 0 and not letters[0].isupper():
            return False
        for position, char in enumerate(letters):
            if char.isupper() and not (
                position + 1 < len(letters) and letters[position + 1].islower()
            ):
                return False
    return True


def _with_space(text: str, start: int, end: int) -> tuple[int, int]:
    """Take the white space before the removal along, or after it at the start of a block."""
    space_start = start
    while space_start > 0 and text[space_start - 1].isspace():
        space_start -= 1
    if space_start > 0:
        return space_start, end
    while end < len(text) and text[end].isspace():
        end += 1
    return 0, end


def _arrows_apart(text: str, found: list[_Found]) -> list[_Found]:
    """Removals that would glue the signs on either side into one arrow keep them apart, as
    `_would_glue` keeps digits apart, but the citation still goes: one character of the white
    space before the removal stays, or else of the white space after it, or a space is put in.
    "⇐ [1]⇒" reads "⇐ ⇒", never "⇐⇒", which a second run reads as a "⇔" the page never
    printed (#2166)."""
    result: list[_Found] = []
    index = 0
    while index < len(found):
        if found[index][2] is not EditKind.REMOVE:
            result.append(found[index])
            index += 1
            continue
        first = index  # removals side by side are one cut
        while (
            index + 1 < len(found)
            and found[index + 1][2] is EditKind.REMOVE
            and found[index + 1][0] == found[index][1]
        ):
            index += 1
        run = found[first : index + 1]
        index += 1
        start, end = run[0][0], run[-1][1]
        low = result[-1][1] if result else 0
        high = found[index][0] if index < len(found) else len(text)
        if not _glues_an_arrow(text, start, end, low, high):
            result += run
        elif text[start].isspace():
            head = (start + 1, *run[0][1:])
            result += ([head] if head[0] < head[1] else []) + run[1:]
        elif text[end - 1].isspace():
            tail = (run[-1][0], end - 1, *run[-1][2:])
            result += run[:-1] + ([tail] if tail[0] < tail[1] else [])
        else:
            reason = "a space stays where the citation went, so the signs around it make no arrow"
            result += [(start, start, EditKind.REPLACE, " ", f"{reason} (TP-03)"), *run]
    return result


def _glues_an_arrow(text: str, start: int, end: int, low: int, high: int) -> bool:
    """True if cutting text[start:end] makes the kept text around it, from `low` to `high`,
    one arrow across the cut ("⇐" and "⇒", "⇐" and "=", "−" and "→")."""
    left = text[max(low, start - _ARROW_REACH) : start]
    right = text[end : min(high, end + _ARROW_REACH)]
    return any(
        match.start() < len(left) < match.end() for match in PIECED_ARROW.finditer(left + right)
    )


def _clear_of_soft_line_ends(text: str, found: list[_Found]) -> list[_Found]:
    """Removals that start at the line break after a soft hyphen start past it: the Unicode
    step drops the hyphen with its break, as a second run, the citation gone, drops it at the
    block's end ("A", a soft hyphen, a line break, "[1]" reads "A"); a removal that took the
    break would set that edit aside and leave the hyphen on the first run alone (#1407)."""
    return [
        (
            clear_of_soft_line_end(text, start, end) if kind is EditKind.REMOVE else start,
            end,
            kind,
            replacement,
            reason,
        )
        for start, end, kind, replacement, reason in found
    ]


def _is_label_word(word: str, numbered: frozenset[str]) -> bool:
    """A capitalised label word ("Eq.", "Fig.", "Table"): "the EM algorithm [5]" and "the
    first step [7]" are citations, "Algorithm [5]" is a number."""
    return word[:1].isupper() and word.lower() in numbered


def _last_mark_at(text: str, kept_end: int, start: int) -> int:
    """Where the last character other than white space in text[kept_end:start] stands, or
    -1 if there is none."""
    window = max(kept_end, start - _LOOK_BACK)
    kept = text[window:start].rstrip()
    return window + len(kept) - 1 if kept else -1


def _before(text: str, position: int) -> str:
    """The text just before a position, as much as the rules look at."""
    return text[max(0, position - _LOOK_BACK) : position]


def _settled(text: str, found: list[_Found]) -> list[_Found]:
    """Drop edits that overlap an earlier one (white space taken along twice); a removal
    that shares only a separator with an earlier removal keeps what it removes beyond it,
    as both go (#1508)."""
    result: list[_Found] = []
    for item in sorted(found, key=lambda item: (item[0], item[1])):
        if result and item[0] < result[-1][1]:
            start = result[-1][1]
            if start >= item[1]:
                continue
            if text[item[0] : start].strip():
                if (
                    item[2] is not EditKind.REMOVE
                    or result[-1][2] is not EditKind.REMOVE
                    or not _SEPARATORS_ONLY.fullmatch(text, item[0], start)
                ):
                    continue
                # "(ibid. (Smith, 2019); Scott 2020)": the inner citation took "; " as a
                # sentence's punctuation (after "ibid."), the outer edit "; Scott 2020"; both
                # go, and the bracket then closes after "ibid." as in "(ibid.; Scott 2020)"
                floor = result[-2][1] if len(result) > 1 else 0
                result[-1] = _closing_after(text, result[-1], item[1], floor)
            item = (start, *item[1:])
        result.append(item)
    return result


def _closing_after(text: str, earlier: _Found, end: int, floor: int) -> _Found:
    """`earlier` starting at the white space before it if removals up to `end` leave
    nothing before a closing bracket there but that white space; never before `floor`,
    where the edit before it ends."""
    if text[end : end + 1] not in (")", "]"):
        return earlier
    start = earlier[0]
    while start > floor and text[start - 1].isspace():
        start -= 1
    if start == earlier[0] or start == floor or text[start - 1] in "([":
        return earlier
    return (start, *earlier[1:])


def _closed(listed: str, and_word: str) -> str:
    """A bracket's list of numbers with `and_word` in place of its last separator: "1, 2, 3"
    is "1, 2 and 3" (#2086)."""
    # found left to right, not by a look ahead to the end, so a long list costs one pass
    separators = list(_LIST_SEPARATOR.finditer(listed))
    if not separators:
        return listed
    return f"{listed[: separators[-1].start()]} {and_word} {listed[separators[-1].end() :]}"


def _printed(text: str) -> str:
    return _SPACE.sub(" ", text).strip()
