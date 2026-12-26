# ruff: noqa: RUF001  (dashes, quotes and symbols are meant as papers print them)
"""URLs, DOIs, arXiv identifiers and e-mail addresses are not read (TP-07, #66, D-167 to D-170).

Unit cases for every kind of link, the line-break rule and the five repair rules, with the
exact spans and reasons, and Hypothesis properties on sentences built around links.
"""

import itertools
from collections import Counter

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from linear_time import assert_linear

from sci2audio.core import BlockKind, Document, Edit, EditKind, Span
from sci2audio.testing import check_text_step, make_document, rebuilt_from_script
from sci2audio.testing.regression import render
from sci2audio.textprep import (
    BUILT_IN_STEPS,
    Category,
    LinkStep,
    Stage,
    Status,
    StepContext,
    TextStep,
    run_steps,
    spoken_text,
)
from sci2audio.textprep.links import find_links

EN = StepContext("en")
STEP = LinkStep()


def read(text: str, kind: BlockKind = BlockKind.PARAGRAPH, label: str = "") -> str:
    """What is read of one block after the links step alone."""
    from sci2audio.core import Block

    document = make_document([Block(kind, text, label=label)])
    lines = render(run_steps(document, EN, (STEP,), strict=True))
    return lines[0] if lines else ""


def edits(text: str) -> list[Edit]:
    return STEP.find(make_document([(BlockKind.PARAGRAPH, text)]), EN)


def links(text: str) -> list[str]:
    return [text[link.start : link.end] for link in find_links(text)]


# ---- what counts as a link ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("at https://github.com/JFChi/PLUE.", ["https://github.com/JFChi/PLUE"]),
        ("at http://x.org/a?b=1&c=2#top, then", ["http://x.org/a?b=1&c=2#top"]),
        ("ftp://ftp.example.org/pub/file.txt", ["ftp://ftp.example.org/pub/file.txt"]),
        ("see www.example.org/data.", ["www.example.org/data"]),
        ("see <https://example.org/a>.", ["https://example.org/a"]),
        ("(https://en.wikipedia.org/wiki/A_(b)) here", ["https://en.wikipedia.org/wiki/A_(b)"]),
        ("(see https://example.org/tool).", ["https://example.org/tool"]),
        ("“https://example.org”", ["https://example.org"]),
        ("at github.com/rycolab/prefix.", ["github.com/rycolab/prefix"]),
        ("doi:10.1000/xyz123.", ["doi:10.1000/xyz123"]),
        ("doi: 10.1000/xyz123", ["doi: 10.1000/xyz123"]),
        ("is 10.1038/s41565-023-01470-8.", ["10.1038/s41565-023-01470-8"]),
        ("on arXiv:2311.03973v2 and", ["arXiv:2311.03973v2"]),
        ("arXiv:hep-th/9901001.", ["arXiv:hep-th/9901001"]),
        ("mail j.doe@uni-example.edu.", ["j.doe@uni-example.edu"]),
        ("mailto:help@example.org.", ["mailto:help@example.org"]),
        ("{wasiahmad,yuant,kwchang}@ucla.edu", ["{wasiahmad,yuant,kwchang}@ucla.edu"]),
        (
            "{franz.nowak, ryan.cotterell}@inf.ethz.ch",
            ["{franz.nowak, ryan.cotterell}@inf.ethz.ch"],
        ),
        ("∗x.d.arsiwalla@gmail.com", ["x.d.arsiwalla@gmail.com"]),
    ],
)
def test_each_kind_of_link_is_found_without_the_sentence_punctuation(
    text: str, found: list[str]
) -> None:
    assert links(text) == found


@pytest.mark.parametrize(
    "text",
    [
        "e.g./i.e. and/or 3.5/4 Fig.2/3",
        "The ratio 10.5/2 and version 10.1/abc",  # a DOI prefix has four to nine digits
        "https:// alone, and www. too",
        "an @mention and a@b without a domain",
        "Smith et al. (2019) and [12]",
        "file.txt/x and readme.md/y",  # not a listed top-level domain
    ],
)
def test_other_text_is_not_a_link(text: str) -> None:
    assert links(text) == []


@pytest.mark.parametrize(
    ("text", "found"),
    [
        # a bracket glued inside the address and closed after white space later in the
        # sentence is a bracket of its own, as with a space before it (#2002)
        (
            "vgl. https://x.org/d(siehe https://x.org/c) stört.",
            ["https://x.org/d", "https://x.org/c"],
        ),
        (
            "Noise https://x.org/d(see https://x.org/c) hurts.",
            ["https://x.org/d", "https://x.org/c"],
        ),
        ("Text https://x.org/d[see the code] here.", ["https://x.org/d"]),
        ("Text https://x.org/d(see e.g. the code) here.", ["https://x.org/d"]),
        ("Text https://x.org/d.(see the code) here.", ["https://x.org/d"]),
        # a bracket closed inside the address stays in it
        (
            "(https://en.wikipedia.org/wiki/Foo_(bar)) here",
            ["https://en.wikipedia.org/wiki/Foo_(bar)"],
        ),
        ("See https://x.org/d(v2) here.", ["https://x.org/d(v2)"]),
        # a glued bracket never closed, or closed only in a later sentence, stays in it
        ("Text https://x.org/d(v2 here.", ["https://x.org/d(v2"]),
        ("Text https://x.org/d(v2 here. Then (more) text.", ["https://x.org/d(v2"]),
        # nor one that would leave no address before it
        ("See http://(Mr 2019) here.", ["http://(Mr"]),
        # inside a bracket opened before the address its closer may be that one's (D-630)
        ("Lee (see https://x.org/a(Smith, 2019), it holds.", ["https://x.org/a(Smith"]),
    ],
)
def test_an_address_ends_before_a_glued_bracket_closed_later_in_the_sentence(
    text: str, found: list[str]
) -> None:
    assert links(text) == found


# ---- line breaks inside a link (D-170) ---------------------------------------------------


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("at https://github.\ncom/citp/policy.", "https://github.\ncom/citp/policy"),
        (
            "at https://github.com/DanHardtDK/\nellipsisGPT3.",
            "https://github.com/DanHardtDK/\nellipsisGPT3",
        ),
        (
            "is https:\n//doi.org/10.1007/s10773-024-05576-0",
            "https:\n//doi.org/10.1007/s10773-024-05576-0",
        ),
        ("https://doi.org/10.1002/acm2.\n13207", "https://doi.org/10.1002/acm2.\n13207"),
        (
            "https://doi.org/10.1000/abc.\n123 for more",
            "https://doi.org/10.1000/abc.\n123",
        ),
        (
            "https://example.org/data.\n95 %x more",
            "https://example.org/data.\n95",
        ),
        (
            "https://example.org/data.\n95 €uro more",
            "https://example.org/data.\n95",
        ),
        (
            "http://www.x.se/files/Whitepaper_\nTFE_202106.pdf",
            "http://www.x.se/files/Whitepaper_\nTFE_202106.pdf",
        ),
        (
            "https://doi.org/\n10.48550/arXiv.2311.03973",
            "https://doi.org/\n10.48550/arXiv.2311.03973",
        ),
        # broken at a hyphen: the link claims the hyphen and the line break (#98)
        (
            "https://aclanthology.org/2023.acl-\nshort.4 here",
            "https://aclanthology.org/2023.acl-\nshort.4",
        ),
        ("DOI 10.18653/v1/2023.acl-\nshort.4.", "10.18653/v1/2023.acl-\nshort.4"),
    ],
)
def test_a_link_broken_at_a_line_end_goes_on_in_the_next_line(text: str, found: str) -> None:
    assert links(text) == [found]


@pytest.mark.parametrize(
    "text",
    [
        "at https://mlco2.github.io/impact,\nbased on a total",  # a comma ends it
        "released at https://github.com/JFChi/PLUE.\nWe demonstrate it.",  # sentence ends
        "see https://example.org/a.\nthe next line",  # no "/" or digits only in the next word
        "see https://example.org/a\nand more",  # no character that cannot end a URL
        # #109, D-449: a common English word after "/" goes on the sentence
        "Data at https://x.org/\nand more text follows.",
        "Data at https://x.org/a_\nThe end.",
        "See https://x.org/code-\nfor details.",
        # #2260: a quantity or a sentence starting with a number on the next line stays
        "The data are at https://example.org/data.\n95 % of them are open.",
        "The data are at https://example.org/data.\n5 mg were given.",
        "The data are at https://example.org/data.\n12 patients were seen.",
        "The data are at https://example.org/data.\n12 of them were open.",
        "The data are at https://doi.org/10.1000/abc.\n5 mg were given.",
        "The data are at https://doi.org/10.1000/abc.\n12 patients were seen.",
    ],
)
def test_a_link_that_ends_at_a_line_end_does_not_take_the_next_line(text: str) -> None:
    (found,) = links(text)
    assert "\n" not in found


@pytest.mark.parametrize(
    ("text", "found"),
    [  # #109: after "/" a word that holds a character of an address, or is no common word
        ("at https://x.org/\nsrc/main.py today", "https://x.org/\nsrc/main.py"),
        ("at https://x.org/\nv2 today", "https://x.org/\nv2"),
        ("at https://github.com/x/\nellipsisGPT3.", "https://github.com/x/\nellipsisGPT3"),
        ("at https://github.com/x/\nrepo today", "https://github.com/x/\nrepo"),
    ],
)
def test_after_a_slash_the_next_line_joins_unless_it_is_a_sentence_word(
    text: str, found: str
) -> None:
    assert links(text) == [found]


def test_the_sentence_after_a_cut_url_keeps_its_words() -> None:
    assert read("Data at https://x.org/\nand more text follows.") == "Data and more text follows."


def test_a_link_broken_at_a_hyphen_is_claimed_whole_so_a_later_hyphen_rule_is_set_aside() -> None:
    class Hyphens(TextStep):
        id = "fake-hyphens"
        languages = ("en",)
        category = Category.CHARACTERS
        stage = Stage.INLINE

        def find(self, document: Document, context: StepContext) -> list[Edit]:
            text = document.blocks[0].text
            at = text.index("-\n")
            return [Edit(Span(0, at, at + 2), EditKind.REMOVE, "join", self.id)]

    for text in [
        "See it at https://aclanthology.org/2023.acl-\nshort.4.",
        "It is 10.18653/v1/2023.acl-\nshort.4.",
    ]:
        document = make_document([(BlockKind.PARAGRAPH, text)])
        run = run_steps(document, EN, (STEP, Hyphens()), strict=True)
        assert [o.status for o in run.outcomes] == [Status.ACCEPTED, Status.SET_ASIDE]


# ---- sentence repair (D-168) ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        # 1. a bracket holding only the link and the words that introduce it
        ("Install it (see https://pypi.org/project/x/). Then run it.", "Install it. Then run it."),
        ("The tool (found at https://example.org/tool) works.", "The tool works."),
        ("A link <https://example.org/a>, then more.", "A link, then more."),
        ("(https://example.org) The text.", "The text."),
        # ... with a preposition before the bracket when a comma or stop follows it
        ("As shown in [https://example.org], it works.", "As shown, it works."),
        # 2. a label; the whole sentence when the label starts it and the link ends it
        ("Data are public. Contact: j.doe@uni-example.edu.", "Data are public."),
        ("Code: https://github.com/a/b. The data are public.", "The data are public."),
        ("Write to the authors (e-mail: j@x.org) for data.", "Write to the authors for data."),
        ("Jane Doe, E-mail: jd@x.org, wrote it.", "Jane Doe, wrote it."),
        ("Code: see https://x.org/a. It runs.", "It runs."),
        # 3. another colon
        ("University of Oxford: https://podcasts.ox.ac.\nuk/xerxes", "University of Oxford"),
        # 4. a preposition or verb before it
        ("The code is released at https://github.com/a/b.", "The code is released."),
        (
            "Calculated using https://mlco2.github.io/impact,\nbased on 100 hours.",
            "Calculated, based on 100 hours.",
        ),
        ("We used the tool at www.example.org to compute it.", "We used the tool to compute it."),
        ("Both are public, see also 10.5281/zenodo.1234567.", "Both are public."),
        # a short sentence or bracket a pointer word starts only points to the link
        ("It works. See https://x.org/a for details. Then more.", "It works. Then more."),
        ("Visit www.example.org.", ""),
        ("It works (see https://x.org/a for the code).", "It works."),
        # ... a longer one may say more, so only the pointer and the link go
        (
            "See https://x.org/a for the code, and note that it is slow.",
            "for the code, and note that it is slow.",
        ),
        # a comma left before a closing bracket goes too
        ("This holds (Smith, 2019, https://x.org/a).", "This holds (Smith, 2019)."),
        # 5. only the link
        ("Copenhagen Business School\ndha.msc@cbs.dk", "Copenhagen Business School"),
        ("https://example.org/a is the page.", "is the page."),
        # a run of links joined by "and" or a comma is one edit
        ("Data are at https://doi.org/10.1007/x and www.example.org/data.", "Data are."),
    ],
)
def test_the_sentence_is_repaired_around_a_removed_link(text: str, spoken: str) -> None:
    assert read(text) == spoken


def test_each_edit_names_the_link_as_printed_and_its_repair() -> None:
    text = (
        "Data are available at https://doi.org/10.1007/\ns10578 and www.example.org/data. "
        "Contact: j.doe@uni-example.edu."
    )
    first, second = edits(text)
    assert first.span == Span(0, 18, text.index(". Contact"))
    assert first.kind is EditKind.REMOVE
    assert first.reason == (
        'URLs "https://doi.org/10.1007/s10578" and "www.example.org/data" are not read; '
        '"at" before them goes too, so the sentence still reads (TP-07)'
    )
    assert second.span == Span(0, text.index(" Contact"), len(text))
    assert second.reason == (
        'e-mail address "j.doe@uni-example.edu" is not read; with the label "Contact:" the '
        "whole sentence goes (TP-07)"
    )
    assert {edit.step for edit in (first, second)} == {"links"}


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        # a repair that reaches over a later link takes it along (#103)
        ("See https://a.org (mirror at www.b.org/x).", "(mirror)."),  # "mirror" is a word
        ("See https://a.org (or www.b.org/x) for details.", ""),
        ("It works (see https://a.org/x and also www.b.org/y).", "It works."),
        ("cf. www.b.org/y See 10.1000/xyz", ""),
        # M2: a removal at the start of a sentence takes the mark after it, not the space
        ("Foo bar. https://x.org/a. Bar baz.", "Foo bar. Bar baz."),
        ("Foo bar. https://x.org/a, then more.", "Foo bar. then more."),
        ("Foo bar. https://x.org/a.) More.", "Foo bar.) More."),
        # S1: the label takes the whole sentence only if nothing but links and their words
        # follow the link
        ("Code: https://x.org/a is where it lives.", "is where it lives."),
        ("Contact: a@b.org or see https://c.org/x.", ""),
        # S4: an e-mail domain stops before a glued sentence
        ("Write to x@ucla.edu.The end.", "Write.The end."),
        ("x@ucla.edu.The end.", "The end."),
        ("Mail X@UCLA.EDU now.", "Mail now."),
        # a pointer sentence needs a purpose after the link, or nothing
        ("See https://x.org/a on the data.", "on the data."),
    ],
)
def test_review_cases_of_the_first_round(text: str, spoken: str) -> None:
    assert read(text) == spoken


def test_merged_runs_are_one_edit_that_names_both_links() -> None:
    (edit,) = edits("It works (see https://a.org/x and also www.b.org/y).")
    assert edit.reason.startswith('URLs "https://a.org/x" and "www.b.org/y" are not read;')


def test_a_long_block_of_links_takes_linear_time() -> None:  # S2
    found = assert_linear(edits, lambda n: "Data at https://x.org/a and more. " * n, 3000)
    assert len(found) == 3000  # 102,000 characters


def test_a_long_block_of_links_glued_to_brackets_takes_linear_time() -> None:  # #2002
    """Each address with a bracket glued inside it looks ahead once, for its first bracket,
    over full stops of abbreviations that end no sentence."""
    found = assert_linear(
        edits,
        lambda n: "Data at https://x.org/a((see e.g. https://x.org/b) e.g. more) and. " * n,
        3000,
    )
    assert len(found) == 6000  # each address ends before its bracket, so two per sentence


def test_a_long_address_of_glued_brackets_takes_linear_time() -> None:  # #2002
    found = assert_linear(
        links, lambda n: "Data at https://x.org/" + "(" * n + " more) here.", 3000
    )
    assert len(found) == 1


def test_a_long_block_of_join_words_before_links_takes_linear_time() -> None:  # #402
    found = assert_linear(edits, lambda n: "We thank Smith and https://x.org here. " * n, 3000)
    assert len(found) == 3000


def test_a_long_block_of_links_after_abbreviations_takes_linear_time() -> None:  # #1116
    """Each link after an abbreviation's full stop asks the abbreviations step's readings
    whether it reads that stop, and that step's readings ask where links go: one pass over
    the block each, the caches emptied before every run so each run asks anew."""
    from sci2audio.textprep import AbbreviationStep, readings

    def run(text: str) -> list[Edit]:
        readings._read.cache_clear()
        readings._links.cache_clear()
        document = make_document([(BlockKind.PARAGRAPH, text)])
        return STEP.find(document, EN) + AbbreviationStep().find(document, EN)

    unit = "See Fig. https://x.org/a. Then e.g. https://x.org/b. More "
    found = assert_linear(run, lambda n: unit * n, 2000)
    assert Counter(edit.step for edit in found) == {"links": 4000, "abbreviations": 2000}


def test_a_pointer_sentence_names_its_pointer_word() -> None:
    (edit,) = edits("See https://x.org/a and www.x.org for details.")
    assert edit.reason == (
        'URLs "https://x.org/a" and "www.x.org" are not read; "See" starts a sentence that only '
        "points to them, so the sentence goes whole (TP-07)"
    )


def test_a_brace_group_keeps_its_spaces_in_the_reason() -> None:
    (edit,) = edits("{franz.nowak, ryan.cotterell}@inf.ethz.ch")
    assert '"{franz.nowak, ryan.cotterell}@inf.ethz.ch"' in edit.reason


def test_a_block_or_footnote_with_nothing_but_links_reads_nothing() -> None:
    assert read("https://github.com/rycolab/") == ""
    assert read("a@b.org, c@d.org") == ""
    assert read("5 https://github.com/huggingface/transformers", BlockKind.FOOTNOTE, "5") == ""
    assert read("∗x.d.arsiwalla@gmail.com", BlockKind.FOOTNOTE, "∗") == ""
    # a label that goes with the link counts as a lead word (#2045, regMMD)
    assert read("∗Corresponding author: pierre.alquier@essec.edu", BlockKind.FOOTNOTE, "∗") == ""
    assert read("5 Contact: a@b.org, c@d.org", BlockKind.FOOTNOTE, "5") == ""
    document = make_document([(BlockKind.PARAGRAPH, "(https://x.org/a)")])
    (edit,) = STEP.find(document, EN)
    assert edit.span == Span(0, 0, 17)
    assert (
        edit.reason
        == 'the text holds nothing but links ("https://x.org/a") and is not read (TP-07)'
    )


def test_a_footnote_with_text_keeps_its_text() -> None:
    text = "4The corpus is publicly available at https://github.\ncom/citp/policy."
    assert read(text, BlockKind.FOOTNOTE, "4") == "4The corpus is publicly available."
    # a label before a link does not empty a note that says more (#2045)
    assert read("5 Code: https://x.org. We thank Bob.", BlockKind.FOOTNOTE, "5").endswith(
        " We thank Bob."
    )
    said = read("∗Corresponding author: Jane Doe, j.doe@x.org", BlockKind.FOOTNOTE, "∗")
    assert "Jane Doe" in said


def test_two_repairs_in_one_block_never_overlap() -> None:
    text = "Data at https://a.org/x at https://b.org/y at https://c.org/z."
    found = edits(text)
    assert len(found) == 3
    assert all(a.span.end <= b.span.start for a, b in itertools.pairwise(found))


@pytest.mark.parametrize(
    "kind", [BlockKind.FURNITURE, BlockKind.TABLE, BlockKind.FORMULA, BlockKind.FIGURE]
)
def test_blocks_a_whole_block_edit_covers_are_skipped(kind: BlockKind) -> None:
    document = make_document([(kind, "see https://example.org/a")])
    assert STEP.find(document, EN) == []


def test_the_step_reads_english_and_german_and_its_switch_reads_links_as_printed() -> None:
    assert STEP.languages == ("en", "de")  # German since #101
    assert STEP.category is Category.LINKS
    assert STEP.stage is Stage.INLINE
    text = "The code is released at https://github.com/a/b."
    document = make_document([(BlockKind.PARAGRAPH, text)])
    off = run_steps(document, EN, (STEP,), switched_off={Category.LINKS}, strict=True)
    assert render(off) == [text]
    french = make_document([(BlockKind.PARAGRAPH, text)], "fr")
    assert run_steps(french, StepContext("fr"), (STEP,), strict=True).not_run == ("links",)


def test_links_run_right_after_the_hidden_runs_and_before_citations() -> None:
    ids = [step.id for step in BUILT_IN_STEPS]
    inline = [step.id for step in BUILT_IN_STEPS if step.stage is Stage.INLINE]
    assert inline[:3] == ["hidden-runs", "links", "citations"]  # hidden runs first (#193)
    assert ids.index("links") < ids.index("citations")


# ---- properties ----------------------------------------------------------------------------

WORDS = st.sampled_from(
    ["data", "are", "the", "code", "is", "released", "available", "see", "at", "from", "and",
     "Contact:", "E-mail:", "URL:", "(see", "(", ")", "via", "using", "on", "x", "Smith"]
)  # fmt: skip
LINKS = st.sampled_from(
    [
        "https://github.com/JFChi/PLUE",
        "https://github.\ncom/citp/policy",
        "https:\n//doi.org/10.1007/s1",
        "https://doi.org/10.1002/acm2.\n13207",
        "www.example.org/data",
        "doi:10.1000/xyz123",
        "10.1038/s41565-023-01470-8",
        "arXiv:2311.03973",
        "j.doe@uni-example.edu",
        "{a,b}@x.org",
        "https://aclanthology.org/2023.acl-\nshort.4",
        "<https://example.org/a>",
    ]
)
ENDS = st.sampled_from([".", ",", ")", "", ".)", ";", ". Then"])
SPACE = st.sampled_from([" ", "\n", "  "])


@st.composite
def sentences(draw: st.DrawFn) -> tuple[str, list[str]]:
    """A text with links in it, and the links as placed."""
    parts, placed = [], []
    for _ in range(draw(st.integers(1, 4))):
        parts += draw(st.lists(WORDS, max_size=4))
        if draw(st.integers(0, 3)) != 1:  # 0, the simplest draw, places one
            link = draw(LINKS)
            placed.append(link)
            parts.append(link + draw(ENDS))
    text = ""
    for part in parts:
        text += (draw(SPACE) if text else "") + part
    return text, placed


@given(sentences())
def test_no_link_is_left_and_only_links_and_repair_words_go(case: tuple[str, list[str]]) -> None:
    text, placed = case
    document = make_document([(BlockKind.PARAGRAPH, text)])
    check_text_step(STEP, [document], allow_ask=False)
    spoken = " ".join(render(run_steps(document, EN, (STEP,), strict=True)))
    for marker in ("https", "www.", "doi:", "10.1038/", "arXiv:", "@"):
        assert marker not in spoken
    repair = {"see", "also", "at", "from", "via", "using", "on", "contact:", "e-mail:", "url:",
              "(see", "(", ")", "and", "released", "available"}  # fmt: skip
    # "released" and "available" introduce a link: "(released at https://...)" goes whole
    kept = Counter(spoken.split())
    for word in Counter(text.split()):
        if any(word.startswith(link.split()[0][:6]) for link in placed) or word.lower() in repair:
            continue
        stripped = word.rstrip(".,;)")
        if stripped and not any(stripped in link for link in placed):
            assert sum(n for w, n in kept.items() if stripped in w) >= 1, (word, text, spoken)
    assert " ." not in spoken
    assert " ," not in spoken  # the generated text has neither, so no repair may make one
    for doubled in ("..", ".,", ",.", ";."):  # a removal at a sentence start leaves none (M2)
        assert spoken.count(doubled) <= text.count(doubled), (doubled, text, spoken)


@given(st.text(max_size=200))
def test_any_text_keeps_the_contract(text: str) -> None:
    check_text_step(STEP, [make_document([(BlockKind.PARAGRAPH, text)])], allow_ask=False)


def test_the_generated_sentences_mostly_hold_links() -> None:
    # density probe (#83): most examples must exercise the step
    found = []

    # Keep the density sample repeatable (#2232). The property itself stays random.
    @settings(derandomize=True, max_examples=max(200, settings.default.max_examples))
    @given(sentences())
    def probe(case: tuple[str, list[str]]) -> None:
        found.append(bool(case[1]))

    probe()
    assert sum(found) / len(found) > 0.6


# ---- join words and glued words around a removed link (#628, #629) ------------------------


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        # a join word before the link goes when another follows it (#628)
        ("Then it and https://x.org/8 and more.", "Then it and more."),
        ("Then it or https://x.org/8 and more.", "Then it and more."),
        ("Then it, and https://x.org/8 and more.", "Then it, and more."),
        ("We use it and https://x.org and the data.", "We use it and the data."),
        # ... not where it starts the sentence, nor where only one join word stands
        ("And https://x.org and more.", "And and more."),
        ("It rains and https://x.org shows it.", "It rains and shows it."),
        ("We use https://x.org and the data.", "We use and the data."),
        # a word glued after the link's closing bracket is a word of its own (#629)
        ("Text (see https://a.org)Smith here.", "Text Smith here."),
        ("Text [see https://a.org]Smith here.", "Text Smith here."),
        ("Text (https://a.org)Smith here.", "Text Smith here."),
        ("Text <https://a.org>Smith here.", "Text Smith here."),
        # ... and quotation marks that hold only the link go with it
        ('Text "https://a.org"Smith here.', "Text Smith here."),
        ("Text “https://a.org” here.", "Text here."),
        ("Text „https://a.org“ here.", "Text here."),
        # ... with lead words too; quotation marks apart from the link stay
        ('Text "see https://a.org" here.', "Text here."),
        ('The tool "X" https://a.org "Y" here.', 'The tool "X" "Y" here.'),
        # ... and also hold the sentence's punctuation, which stays as after a bare link (#1245)
        ('The code is at "https://a.org/code." Then more.', "The code is. Then more."),
        ('The code is at "https://a.org/code!" Then more.', "The code is! Then more."),
        ('Text "https://a.org/code;" then more.', "Text; then more."),
        ('The code is at "https://a.org/code." for all.', "The code is for all."),
        # ... and spaced and single guillemets (#1245)
        ("The code is at « https://example.org/a » now.", "The code is now."),
        ("The code is at ‹https://example.org/a› now.", "The code is now."),
        ("The code is at ›https://example.org/a‹ now.", "The code is now."),
        ("See ‹https://a.org›Smith.", "See Smith."),
        # a full stop before a pointer phrase with its own link ends the sentence (#1230)
        (
            "The data are at https://a.org. see https://b.org. Then more.",
            "The data are. Then more.",
        ),
        # a bracket glued after a later closing bracket still wins (#371)
        ("Text (see https://example.org/a)b)(more) here.", "Text (more) here."),
    ],
)
def test_join_words_and_glued_words_around_a_removed_link(text: str, spoken: str) -> None:
    assert read(text) == spoken


def test_the_reasons_name_the_join_word_and_the_quotation_marks() -> None:
    (edit,) = edits("Then it and https://x.org/8 and more.")
    assert edit.reason == (
        'URL "https://x.org/8" is not read; "and" before it goes too, as another follows it (TP-07)'
    )
    (edit,) = edits('Text "https://a.org"Smith here.')
    assert edit.reason == (
        'URL "https://a.org" is not read; the quotation marks around it go too (TP-07)'
    )


def test_the_closing_mark_after_the_punctuation_goes_in_an_edit_of_its_own() -> None:  # #1245
    text = 'The code is at "https://a.org/code." Then more.'
    link, closer = edits(text)
    assert text[link.span.start : link.span.end] == ' at "https://a.org/code'
    assert text[closer.span.start : closer.span.end] == '"'
    assert closer.reason == (
        'URL "https://a.org/code" is not read; the closing quotation mark after its '
        "punctuation goes with it, the punctuation stays the sentence's (TP-07)"
    )


@pytest.mark.parametrize(
    ("text", "removed", "reason"),
    [
        # where the whole sentence goes, its punctuation goes too: one edit takes the closing
        # mark along and its reason says nothing of punctuation that stays
        (
            '"https://a.org/code." Then more.',
            '"https://a.org/code."',
            'URL "https://a.org/code" is not read; the quotation marks around it go too (TP-07)',
        ),
        (
            'Code: "https://a.org/code." Then more.',
            'Code: "https://a.org/code."',
            'URL "https://a.org/code" is not read; the quotation marks around it go too; with '
            'the label "Code:" the whole sentence goes (TP-07)',
        ),
        (
            'Text. "https://a.org/code." Then more.',
            ' "https://a.org/code."',
            'URL "https://a.org/code" is not read; the quotation marks around it go too (TP-07)',
        ),
    ],
)
def test_the_closing_mark_goes_with_a_sentence_that_goes_whole(
    text: str, removed: str, reason: str
) -> None:  # #1245
    (edit,) = edits(text)
    assert (text[edit.span.start : edit.span.end], edit.reason) == (removed, reason)
    assert read(text) == ("Text. Then more." if text.startswith("Text.") else "Then more.")


def test_a_long_block_of_join_words_around_links_takes_linear_time() -> None:  # #628
    found = assert_linear(edits, lambda n: "Then it and https://x.org and more. " * n, 3000)
    assert len(found) == 3000


def _both_runs(text: str, language: str) -> tuple[str, str]:
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    context = StepContext(language)
    first = run_steps(document, context, strict=True)
    assert not first.problems
    second = run_steps(rebuilt_from_script(document, first.script()), context, strict=True)
    return spoken_text(first.script()), spoken_text(second.script())


@pytest.mark.parametrize("language", ["en", "de"])
@pytest.mark.parametrize(
    ("printed", "said"),
    [
        # the soft hyphen split the line right before the link: it goes too (#2050)
        ("A­\nhttps://x.org more", "A more"),
        ("A­\nhttps://x.org", "A"),
        ("A­\nhttps://x.org.", "A."),
        ("A­\nwww.x.org more", "A more"),
        ("Mod­\nhttps://x.org/a ell more", "Mod ell more"),
        # with no line break, and before a removed citation (#1407), as before
        ("A­ https://x.org more", "A more"),
        ("A­\n[1] more", "A more"),
    ],
)
def test_a_soft_hyphen_at_a_line_end_before_a_removed_link_reads_the_same_on_a_second_run(
    printed: str, said: str, language: str
) -> None:
    first, second = _both_runs(printed, language)
    assert first == said
    assert second == first
