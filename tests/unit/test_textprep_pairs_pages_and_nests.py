"""Citation pairs and page brackets, a join word or full stop after a removed link, and
subject nests and year shells around several citations: the second textprep batch of v1.2,
PR 3 (#257, #258, #372, #375; D-668); lists of citation brackets, every name of a subject
nest and a join word before a removed link: batch B9 (#414, #415, #402; D-791). Every row is
read by the whole chain, and a second run reads it the same."""

import re

import pytest
from hypothesis import assume, example, given
from hypothesis import strategies as st

from sci2audio.core import BlockKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.citations import CitationStep
from sci2audio.textprep.links import LinkStep


def read_all(text: str, language: str = "en") -> str:
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    script = run_steps(document, StepContext(language), strict=True).script()
    again = rebuilt_from_script(document, script)
    second = run_steps(again, StepContext(language), strict=True).script()
    first = spoken_text(script, show_pauses=True)
    assert spoken_text(second, show_pauses=True) == first, (text, first)
    return first


# ---- #257 a bracket that would go, joined to one the sentence needs ------------------------


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "Between [1] and [3] it lies.", "Between references 1 and 3 it lies."),
        ("en", "Between [1] and [3].", "Between references 1 and 3."),
        # an aside pair goes whole, as an aside list of three does (#624 ruling; read "noise
        # references 12 and 13 here." before, D-668) ...
        ("en", "noise [12] and [13] here.", "noise here."),
        ("en", "It holds [1, 2] and [3\u20135] here.", "It holds here."),
        ("de", "Es gilt [1] und [3] hier.", "Es gilt hier."),
        # ... but words that need two items need the pair (#624 ruling, #1298)
        ("en", "It holds both [1] and [3] here.", "It holds both references 1 and 3 here."),
        ("en", "Both [1] and [3] show it.", "Both references 1 and 3 show it."),
        ("de", "Beide [1] und [3] zeigen es.", "Beide Quellen 1 und 3 zeigen es."),
        ("de", "Die beiden [1] und [3] zeigen es.", "Die beiden Quellen 1 und 3 zeigen es."),
        # ... and after "as", "z. B." and "bspw." the sentence needs it, as it needs a single
        # bracket or a list there (#1396; "As show, it holds." otherwise)
        ("en", "As [1] and [3] show, it holds.", "As references 1 and 3 show, it holds."),
        ("en", "It holds, as [1] and [3] show.", "It holds, as references 1 and 3 show."),
        ("en", "Such as [1] and [3] here.", "Such as references 1 and 3 here."),
        ("en", "It has [1] and [3] here.", "It has here."),
        ("de", "Es gilt z. B. [1] und [3].", "Es gilt zum Beispiel Quellen 1 und 3."),
        ("de", "Es gilt z.B. [1] und [3].", "Es gilt zum Beispiel Quellen 1 und 3."),
        ("de", "Es gilt bspw. [1] und [3].", "Es gilt beispielsweise Quellen 1 und 3."),
        ("de", "Es liegt zwischen [1] und [3].", "Es liegt zwischen Quellen 1 und 3."),
        # a needed "or" pair keeps its reading in a run with an author-year citation (#111)
        (
            "en",
            "It holds [1] or [3] and (Smith, 2019) here.",
            "It holds references 1 or 3 and Smith here.",
        ),
        (
            "de",
            "Es gilt [1] oder [3] und (Müller, 2019) hier.",
            "Es gilt Quellen 1 oder 3 und Müller hier.",
        ),
        ("en", "It holds [1] and [3] and (Smith, 2019) here.", "It holds here."),
        # a confidence interval and a citation are no pair: the citation reads as before (#151)
        ("en", "CI [1, 3] and [12] here.", "confidence interval 1 to 3 and reference 12 here."),
        ("en", "Between [1] and [3, 4] it lies.", "Between references 1, 3 and 4 it lies."),
        ("en", "Between [1, 2] and [3] it lies.", "Between references 1, 2 and 3 it lies."),
        ("en", "Between [1] and [3\u20135] it lies.", "Between references 1 and 3 to 5 it lies."),
        ("de", "Zwischen [1] und [3] liegt es.", "Zwischen Quellen 1 und 3 liegt es."),
        # "or" / "oder" join a pair as "and" does (#622)
        ("en", "It holds [1] or [3] here.", "It holds references 1 or 3 here."),
        ("de", "Zwischen [1] oder [3] liegt es.", "Zwischen Quellen 1 oder 3 liegt es."),
        # two brackets the sentence needs read once over both, as a needed list does (#414,
        # D-791; read "reference 1 and reference 3" before)
        ("en", "It was shown in [1] and [3].", "It was shown in references 1 and 3."),
        ("en", "[1] and [3] show it.", "References 1 and 3 show it."),
        # a partner that is no citation, a German decimal interval: no pair, so the first is
        # read alone, needed after "between" (#1298; read "Between and [x]" before, the first
        # one lost)
        ("en", "Between [1] and [x] it lies.", "Between reference 1 and [x] it lies."),
        ("en", "Between [1] and [MH17] it lies.", "Between reference 1 and [MH17] it lies."),
        (
            "en",
            "Between [1] and [0.5, 1.5] it lies.",
            "Between reference 1 and [0.5, 1.5] it lies.",
        ),
        # a number glued on: the pair stays as printed whole, as "[2]2" does, so no object is
        # lost and none is cut off (#2085 ruling, replacing #1298's "Between reference 1 and
        # [3]2")
        ("en", "Between [1] and [3]2 it lies.", "Between [1] and [3]2 it lies."),
        ("de", "Zwischen [1] und [3]2 liegt es.", "Zwischen [1] und [3]2 liegt es."),
        (
            "de",
            "Zwischen [1] und [1,5; 2,5] liegt es.",
            "Zwischen Quelle 1 und [1 Komma 5; 2 Komma 5] liegt es.",
        ),
    ],
)
def test_a_pair_of_citations_reads_as_one(language: str, printed: str, said: str) -> None:
    assert read_all(printed, language) == said


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("Between [MH17] and [Fa14] it lies.", "Between references MH17 and Fa14 it lies."),
        # a key and a number are no pair: each is read alone, the key needed after "between"
        # (#1298)
        ("Between [MH17] and [3] it lies.", "Between reference MH17 and reference 3 it lies."),
    ],
)
def test_a_pair_of_listed_keys_reads_as_one(printed: str, said: str) -> None:
    document = make_document(
        [
            (BlockKind.PARAGRAPH, printed),
            (BlockKind.HEADING, "References"),
            (BlockKind.PARAGRAPH, "[MH17] M. Maass and D. Herrmann. A tool. 2017."),
            (BlockKind.PARAGRAPH, "[Fa14] S. Fahl. Causes. 2014."),
        ]
    )
    script = run_steps(document, StepContext("en"), strict=True).script()
    assert spoken_text([piece for piece in script if piece.span.block == 0]) == said


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "In [12, p. 3] it is.", "In reference 12, page 3 it is."),
        ("en", "In [12, page 3] it is.", "In reference 12, page 3 it is."),
        ("en", "In [12, pp. 3-5] it is.", "In reference 12, pages 3 to 5 it is."),
        ("en", "This holds [12, pp. 3\u20135].", "This holds."),
        ("de", "In [12, S. 3] steht es.", "In Quelle 12, Seite 3 steht es."),
        ("de", "Wie in [12, Seite 3] steht es.", "Wie in Quelle 12, Seite 3 steht es."),
        ("de", "Das gilt [12, S. 3].", "Das gilt."),
        # several sources, a page that is no number, or a key the document does not list
        ("en", "This holds [12, p. 3; 14] here.", "This holds [12, page 3; 14] here."),
        ("en", "In [12, p. 3a] it is.", "In [12, page 3a] it is."),
        ("en", "In [MH17, p. 3] it is.", "In [MH17, page 3] it is."),
    ],
)
def test_a_numeric_citation_with_a_page(language: str, printed: str, said: str) -> None:
    assert read_all(printed, language) == said


# ---- #257 a join word after a link that went ----------------------------------------------


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "We thank https://x.org and Smith (2019).", "We thank Smith."),
        ("en", "We thank https://x.org or Smith.", "We thank Smith."),
        ("en", "We thank and https://x.org and Smith.", "We thank and Smith."),
        ("de", "Wir danken https://x.org und Müller (2019).", "Wir danken Müller."),
        ("de", "Wir danken https://x.org oder Müller.", "Wir danken Müller."),
        # only after a word and before a capital word, and only for a link that went alone
        ("en", "We use https://x.org and then run it.", "We use and then run it."),
        ("en", "We thank https://x.org and the authors.", "We thank and the authors."),
        ("en", "We thank, https://x.org and Smith.", "We thank, and Smith."),
        ("en", "We thank https://x.org and 3 others.", "We thank and 3 others."),
        ("en", "We downloaded it from https://x.org and ran it.", "We downloaded it and ran it."),
        ("en", "We downloaded it from https://x.org and Smith.", "We downloaded it and Smith."),
        # a join word before the link goes too when the link ends a list (#402, D-791; read
        # "We thank Smith and here." before)
        ("en", "We thank Smith and https://x.org here.", "We thank Smith here."),
    ],
)
def test_a_join_word_after_a_removed_link(language: str, printed: str, said: str) -> None:
    assert read_all(printed, language) == said


# ---- #258 the link's full stop after an abbreviation's ------------------------------------


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "Smith et al. https://x.org. Then more.", "Smith et al. Then more."),
        ("en", "Smith et al. https://x.org.", "Smith et al."),
        ("en", "Smith et al. https://x.org. then more.", "Smith et al. then more."),
        ("en", "The answer is in Fig. https://x.org. Then.", "The answer is in Fig. Then."),
        ("en", "See Smith et al. (https://x.org). Then more.", "See Smith et al. Then more."),
        (
            "de",
            "Wir zeigen das in Abb. https://x.org. Dann mehr.",
            "Wir zeigen das in Abb. Dann mehr.",
        ),
        # an abbreviation read with its full stop keeps the link's as the sentence end
        ("en", "We use e.g. https://x.org. Then more.", "We use for example. Then more."),
        (
            "de",
            "Daten finden sich u. a. unter https://x.org. Dann mehr.",
            "Daten finden sich unter anderem. Dann mehr.",
        ),
        ("en", "Smith et al. https://x.org.) Then more.", "Smith et al.) Then more."),
        ("en", "Fig. https://x.org. 3 shows it.", "Figure 3 shows it."),
        # read with its full stop ("Figure"), or right before the next link: as before
        ("en", "Fig. (https://x.org). Then more.", "Figure. Then more."),
        ("en", "Fig. https://x.org. https://x.org 3 shows it.", "Fig.. 3 shows it."),
        # no abbreviation: the link's full stop ends the sentence, as before
        ("en", "We use https://x.org. Then more.", "We use. Then more."),
    ],
)  # fmt: skip
def test_no_two_full_stops_after_an_abbreviation(language: str, printed: str, said: str) -> None:
    assert read_all(printed, language) == said


# ---- #414 a list of citation brackets is one citation (B9, D-791) -------------------------


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        # an aside list goes whole, as one bracket of a range does
        ("en", "It holds [1], [2] and [3] here.", "It holds here."),
        ("en", "It holds [1], [2], [3] and [4] here.", "It holds here."),
        ("en", "It holds [1], [2], and [3] here.", "It holds here."),
        ("en", "It holds [1, 2], [3] and [4] here.", "It holds here."),
        ("en", "It holds [2\u20136], [8] and [9].", "It holds."),
        ("en", "It holds [1], [2] and [3]. Then", "It holds. Then"),
        ("en", "It holds [1], [2], here.", "It holds, here."),
        ("de", "Es gilt [1], [2] und [3] hier.", "Es gilt hier."),
        # "and" anywhere in the list, or none
        ("en", "It holds [1] and [2], [3] here.", "It holds here."),
        (
            "en",
            "As shown in [1] and [2], [3], it holds.",
            "As shown in references 1, 2 and 3, it holds.",
        ),
        ("en", "It holds [1] and [2] and [3] here.", "It holds here."),
        ("en", "It holds [1], [2] here.", "It holds here."),
        ("en", "It holds [1],[2],[3] here.", "It holds here."),
        # a needed list is read once over all its brackets
        (
            "en",
            "As shown in [1], [2] and [3], it holds.",
            "As shown in references 1, 2 and 3, it holds.",
        ),
        (
            "en",
            "As shown in [1], [2], [3], it holds.",
            "As shown in references 1, 2 and 3, it holds.",
        ),
        (
            "en",
            "As shown in [1], [2], and [3], it holds.",
            "As shown in references 1, 2 and 3, it holds.",
        ),
        ("en", "As shown in [1] and [3], it holds.", "As shown in references 1 and 3, it holds."),
        (
            "en",
            "As shown in [1, 2], [3\u20135] and [9].",
            "As shown in references 1, 2, 3 to 5 and 9.",
        ),
        ("en", "[1], [2] and [3] show it.", "References 1, 2 and 3 show it."),
        ("en", "It holds. [1], [2] and [3] show it.", "It holds. References 1, 2 and 3 show it."),
        ("en", "Refs. [1], [2] and [3] show it.", "References 1, 2 and 3 show it."),
        ("en", "See Refs. [1], [2] and [3].", "See references 1, 2 and 3."),
        # the reading takes the place of "Refs." and the list goes, past a removal between
        (
            "en",
            "Refs. (see https://x.org) [1], [2] and [3] show it.",
            "References 1, 2 and 3 show it.",
        ),
        (
            "de",
            "Wie in [1], [2] und [3] gezeigt, gilt es.",
            "Wie in Quellen 1, 2 und 3 gezeigt, gilt es.",
        ),
        ("de", "[1], [2] und [3] zeigen es.", "Quellen 1, 2 und 3 zeigen es."),
        # "or" joins a list as "and" does (#622): an aside one goes whole, one after "between"
        # is read (#1298)
        ("en", "Between [1], [2] or [3] it lies.", "Between references 1, 2 or 3 it lies."),
        ("de", "Es gilt [1], [2] oder [3] hier.", "Es gilt hier."),
        ("en", "As shown in [1], [2] or [3].", "As shown in references 1, 2 or 3."),
        # a numeric bracket with a page is an item: the aside list goes whole (#625; before, the
        # page bracket went alone and "It holds, references 4 and 5 here." was left)
        ("en", "It holds [12, p. 3], [4] and [5] here.", "It holds here."),
        # what is no item: a bracket glued to a word, a number glued after, maths; the brackets
        # after it are an aside pair, which goes whole as an aside list of three after it does
        # (#624 ruling; "references 2 and 3" and "Quellen 5 und 6" were read before)
        # a letter glued after the list is read as its own word, as after one bracket ("[3]x",
        # #629); before #326 the pair read "3x" on run 1 and "3 times" on run 2
        ("en", "It holds [1], [2] and [3]x here.", "It holds x here."),
        # after a sign the run stays as printed whatever its first bracket holds, an interval
        # with a 0 too (#634; went as an aside list before, #1425)
        ("en", "x \u2208 [0, 1], [2] and [3] here.", "x element of [0, 1], [2] and [3] here."),
        (
            "en",
            "x \u2208 [0, 1], [2], [3] and [4] here.",
            "x element of [0, 1], [2], [3] and [4] here.",
        ),
        # the brackets may be values as well as citations: removing them would guess (#1425)
        ("de", "x \u2208 [0, 1], [2] und [3] hier.", "x Element von [0, 1], [2] und [3] hier."),
        (
            "en",
            "CIs [1, 3], [2, 4] and [5, 6] hold.",
            "confidence intervals 1 to 3, 2 to 4 and 5 to 6 hold.",
        ),
        (
            "de",
            "Es gilt [1,2; 3,4], [5] und [6] hier.",
            "Es gilt [1 Komma 2; 3 Komma 4], hier.",
        ),
    ],
)
def test_a_list_of_citation_brackets_is_one_citation(
    language: str, printed: str, said: str
) -> None:
    assert read_all(printed, language) == said


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        (
            "en",
            "Figure [2], [12, p. 3] and [4] show it.",
            "Figure [2], [12, page 3] and [4] show it.",
        ),
        (
            "en",
            "Figure [2], [4] and [12, p. 3] show it.",
            "Figure [2], [4] and [12, page 3] show it.",
        ),
        (
            "de",
            "Abbildung [2], [12, S. 3] und [4] zeigen es.",
            "Abbildung [2], [12, Seite 3] und [4] zeigen es.",
        ),
        (
            "de",
            "Abbildung [2], [4] und [12, S. 3] zeigen es.",
            "Abbildung [2], [4] und [12, Seite 3] zeigen es.",
        ),
    ],
)
def test_a_paged_bracket_in_a_run_after_a_label_word_stays_as_printed(
    language: str, printed: str, said: str
) -> None:
    """A run whose first bracket is no citation stays as printed whole, a paged bracket in it
    too, so its page is never heard as a reference (#634 ruling; its later brackets read as
    D-668 pairs before, the paged one with its page word, #625)."""
    once = read_all(printed, language)
    assert once == said
    assert read_all(once, language) == once


@pytest.mark.parametrize(
    ("printed", "named"),
    [
        ("It holds [1], [2] and [3] here.", 'list of numeric citations "[1], [2] and [3]"'),
        (
            "It holds [12, p. 3], [4] and [5] here.",
            'list of numeric citations "[12, p. 3], [4] and [5]"',
        ),
        (
            "As shown in [4], [12, p. 3] and [5].",
            'citation "[4], [12, p. 3] and [5]" is part of',
        ),
        ("As shown in [1], [2] and [3], it holds.", 'citation "[1], [2] and [3]" is part of'),
        # needed after "between" itself, it is named as a needed list is (#1298)
        ("Between [1] and [3] it lies.", 'citation "[1] and [3]" is part of'),
        # an aside pair goes in one edit that names the pair as printed (#624, D-175); it was
        # 'citations "[12] and [13]" are part of' before (D-668)
        ("noise [12] and [13] here.", 'pair of numeric citations "[12] and [13]" is not read'),
        ("It holds both [1] and [3] here.", 'citations "[1] and [3]" are part of'),
    ],
)
def test_a_list_is_named_whole_in_its_reason(printed: str, named: str) -> None:
    (edit,) = CitationStep().find(
        make_document([(BlockKind.PARAGRAPH, printed)]), StepContext("en")
    )
    assert named in edit.reason


def test_an_or_list_is_one_citation_and_so_is_one_that_mixes_and_and_or() -> None:
    """#622 (follow-up F1 of #414): a list joined by "or" is one citation, read with its
    "or"; so is a run that mixes "and" and "or", each join word read as printed (#1255)."""
    assert read_all("It holds [1], [2] or [3] here.") == "It holds here."
    assert read_all("As shown in [1] or [3].") == "As shown in references 1 or 3."
    assert read_all("It holds [1] and [2] or [3] here.") == "It holds here."
    mixed = read_all("As shown in [1] and [2] or [3].")
    assert mixed == "As shown in references 1 and 2 or 3."


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        (
            "It was found in [MH17], [Fa14] and [Ka20].",
            "It was found in references MH17, Fa14 and Ka20.",
        ),
        ("It holds [MH17], [Fa14] and [Ka20] here.", "It holds here."),
    ],
)
def test_a_list_of_listed_keys_is_one_citation(printed: str, said: str) -> None:
    assert _with_keys(printed) == said


def test_keys_and_numbers_make_no_one_list() -> None:
    """A key and a number are no list: the keys' list is decided apart from the number."""
    said = _with_keys("It holds [MH17], [Fa14] and [3] here.")
    assert "MH17" not in said
    assert "reference 3" in said


def _with_keys(printed: str) -> str:
    document = make_document(
        [
            (BlockKind.PARAGRAPH, printed),
            (BlockKind.HEADING, "References"),
            (BlockKind.PARAGRAPH, "[MH17] M. Maass and D. Herrmann. A tool. 2017."),
            (BlockKind.PARAGRAPH, "[Fa14] S. Fahl. Causes. 2014."),
            (BlockKind.PARAGRAPH, "[Ka20] K. Kam. A survey. 2020."),
        ]
    )
    script = run_steps(document, StepContext("en"), strict=True).script()
    return spoken_text([piece for piece in script if piece.span.block == 0])


# ---- #415 subject nests keep every name (B9, D-791) ---------------------------------------


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "((Smith, 2019) 2021) is cited.", "Smith is cited."),
        ("en", "(see (Smith, 2019); (Lee, 2018)) is cited.", "Smith and Lee is cited."),
        ("en", "((Smith, 2019) (Lee, 2018)) is cited.", "Smith and Lee is cited."),
        ("en", "((Smith, 2019) (Lee, 2018) (Kim, 2017)) is cited.", "Smith, Lee and Kim is cited."),
        ("en", "((Smith, 2019); and (Lee, 2018)) is cited.", "Smith and Lee is cited."),
        ("en", "((Smith, 2019), & (Lee, 2018)) is cited.", "Smith and Lee is cited."),
        ("en", "(Jones, 2020; ; (Smith, 2019)) is cited.", "Jones and Smith is cited."),
        ("en", "((Smith, 2019); (Lee, 2018) 2021) is cited.", "Smith and Lee is cited."),
        # lead words, a join word or an empty part, and a year shell, together
        ("en", "(see (Smith, 2019); and (Lee, 2018)) is cited.", "Smith and Lee is cited."),
        ("en", "(see (Smith, 2019); ; (Lee, 2018)) is cited.", "Smith and Lee is cited."),
        ("en", "((Smith, 2019); ; (Lee, 2018)) is cited.", "Smith and Lee is cited."),
        ("en", "((Smith, 2019); and (Lee, 2018) 2021) is cited.", "Smith and Lee is cited."),
        (
            "de",
            "(vgl. (Müller, 2019); und (Lee, 2018)) wird zitiert.",
            "Müller und Lee wird zitiert.",
        ),
        ("en", "((Smith, 2019)) is cited.", "Smith is cited."),
        ("en", "(see (Smith, 2019)) is cited.", "Smith is cited."),
        ("en", "Shown by ((Smith, 2019) (Lee, 2018)).", "Shown by Smith and Lee."),
        # the flat forms read the same
        ("en", "(Smith, 2019; and Lee, 2018) is cited.", "Smith and Lee is cited."),
        # a join word before lead words too (read "Lee is cited." before)
        ("en", "(Smith, 2019; and see Lee, 2018) is cited.", "Smith and Lee is cited."),
        ("de", "(Müller, 2019; und vgl. Lee, 2018) wird zitiert.", "Müller und Lee wird zitiert."),
        ("en", "(Jones, 2020; ; Smith, 2019) is cited.", "Jones and Smith is cited."),
        # a join word joins a part to the one before it: after one that is no citation, it
        # opens none (#621)
        ("en", "(RNNGs; and Dyer et al., 2016) help.", "(RNNGs; and Dyer et al., 2016) help."),
        ("en", "(RNNGs; Dyer et al., 2016; and Kim, 2019) help.", "(RNNGs) help."),
        # as an aside the nest still goes whole
        ("en", "It holds ((Smith, 2019) (Lee, 2018)) here.", "It holds here."),
        ("en", "It holds ((Smith, 2019) 2021) here.", "It holds here."),
        ("en", "It holds ((Smith, 2019)) here.", "It holds here."),
        # other text in the nest: as before
        ("en", "((Smith, 2019) Jones, 2020) is cited.", "Jones is cited."),
        ("en", "(foo (Smith, 2019); Jones, 2020) is cited.", "(foo) is cited."),
        ("de", "((Müller, 2019) 2021) wird zitiert.", "Müller wird zitiert."),
        ("de", "(vgl. (Müller, 2019); (Lee, 2018)) wird zitiert.", "Müller und Lee wird zitiert."),
        ("de", "((Müller, 2019) (Lee, 2018)) wird zitiert.", "Müller und Lee wird zitiert."),
        ("de", "((Müller, 2019); und (Lee, 2018)) wird zitiert.", "Müller und Lee wird zitiert."),
        ("de", "(Jones, 2020; ; (Müller, 2019)) wird zitiert.", "Jones und Müller wird zitiert."),
        ("de", "(Müller, 2019; und Lee, 2018) wird zitiert.", "Müller und Lee wird zitiert."),
    ],
)
def test_a_subject_nest_keeps_every_name(language: str, printed: str, said: str) -> None:
    assert read_all(printed, language) == said


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        # M1: an inner bracket after lead words with a flat part after it names them all as
        # one list (#626 ruling; read "Smith and Lee, Lee" before)
        (
            "en",
            "(see (Smith, 2019; Lee, 2020), Lee, 2020) found it.",
            "Smith, Lee and Lee found it.",
        ),
        (
            "en",
            "(see (Smith, 2019; Lee, 2020), Jones, 2020) is cited.",
            "Smith, Lee and Jones is cited.",
        ),
        (
            "de",
            "(vgl. (Müller, 2019; Lee, 2020), Jones, 2020) wird zitiert.",
            "Müller, Lee und Jones wird zitiert.",
        ),
        # M2: "; and" after an inner citation that lead words open reads as the flat form ...
        ("en", "(e.g. (Smith, 2019); and Jones, 2020) is cited.", "Smith and Jones is cited."),
        (
            "en",
            "(e.g. (Smith, 2019; Lee, 2020); and Jones, 2020) is cited.",
            "Smith, Lee and Jones is cited.",
        ),
        (
            "de",
            "(z. B. (Müller, 2019); und Jones, 2020) wird zitiert.",
            "Müller und Jones wird zitiert.",
        ),
        # ... and after "see"/"vgl.": the nest is decided by its parts (#626 ruling; read
        # "(see Smith; and Jones, 2020)" before)
        ("en", "(see (Smith, 2019); and Jones, 2020) is cited.", "Smith and Jones is cited."),
        (
            "en",
            "(see (Smith, 2019; Lee, 2020); and Jones, 2020) is cited.",
            "Smith, Lee and Jones is cited.",
        ),
        (
            "de",
            "(vgl. (Müller, 2019); und Jones, 2020) wird zitiert.",
            "Müller und Jones wird zitiert.",
        ),
    ],
)
def test_a_lead_word_nest_with_a_flat_part_reads_its_names_once(
    language: str, printed: str, said: str
) -> None:
    """#621."""
    once = read_all(printed, language)
    assert once == said
    assert read_all(once, language) == once


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "Table [1], [2] and [3] show it.", "Table [1], [2] and [3] show it."),
        ("en", "Table [1], [2], [3] and [4] show it.", "Table [1], [2], [3] and [4] show it."),
        (
            "en",
            "The values x = [1], [2] and [3] hold.",
            "The values x equals [1], [2] and [3] hold.",
        ),
        ("en", "x = [1], [2], [3] and [4] hold.", "x equals [1], [2], [3] and [4] hold."),
        ("en", "Eq. [1], [2] and [3] hold.", "Equation [1], [2] and [3] hold."),
        ("en", "It holds[1], [2] and [3] here.", "It holds[1], [2] and [3] here."),
        ("en", "50% [1], [2] and [3] hold.", "50% [1], [2] and [3] hold."),
        ("de", "Siehe Tabelle [1], [2] und [3].", "Siehe Tabelle [1], [2] und [3]."),
        (
            "de",
            "Tabelle [1], [2], [3] und [4] zeigen es.",
            "Tabelle [1], [2], [3] und [4] zeigen es.",
        ),
        ("de", "Es gilt x = [1], [2] und [3] hier.", "Es gilt x gleich [1], [2] und [3] hier."),
        ("de", "x = [1], [2], [3] und [4] gelten.", "x gleich [1], [2], [3] und [4] gelten."),
        ("de", "Es gilt[1], [2] und [3] hier.", "Es gilt[1], [2] und [3] hier."),
        # whatever joins the run: ", and", "or" (#622, #1255), a page (#625)
        ("en", "Table [1], [2], and [3] show it.", "Table [1], [2], and [3] show it."),
        (
            "en",
            "Table [1], [2] and [3] or [4] show it.",
            "Table [1], [2] and [3] or [4] show it.",
        ),
        (
            "en",
            "Figure [2], [12, p. 3] and [4] show it.",
            "Figure [2], [12, page 3] and [4] show it.",
        ),
        # an interval first: the bracket after it reads as before (#151)
        (
            "en",
            "CI [1, 3] and [12] show it.",
            "confidence interval 1 to 3 and reference 12 show it.",
        ),
        (
            "de",
            "Das KI [1, 3] und [12] gilt.",
            "Das Konfidenzintervall 1 bis 3 und Quelle 12 gilt.",
        ),
    ],
)
def test_a_run_whose_first_bracket_is_no_citation_reads_as_printed(
    language: str, printed: str, said: str
) -> None:
    """#634 ruling: after a label word, a sign or glued to a word the later brackets of a run
    are of the first one's kind, a label's numbers or values, so the whole run stays as
    printed and loses no item (read one by one before, an aside "and" pair as references:
    "Table [1], references 3 and 4", 2 lost). After a statistics word they are not (#151)."""
    once = read_all(printed, language)
    assert once == said
    assert read_all(once, language) == once


# ---- #402 a join word before a removed last link (B9, D-791) ------------------------------


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "We thank Smith and https://x.org here.", "We thank Smith here."),
        ("en", "We thank Smith, Lee, and https://x.org here.", "We thank Smith, Lee here."),
        ("en", "We thank Smith, Lee and https://x.org for help.", "We thank Smith, Lee for help."),
        ("en", "We thank Smith or https://x.org here.", "We thank Smith here."),
        ("en", "We thank Smith and www.x.org here.", "We thank Smith here."),
        ("de", "Wir danken Müller und https://x.org hier.", "Wir danken Müller hier."),
        ("de", "Wir danken Müller oder https://x.org hier.", "Wir danken Müller hier."),
        # it stays where it joins clauses: no name before it
        ("en", "It rains and https://x.org shows it.", "It rains and shows it."),
        ("en", "We ran it, and https://x.org shows it.", "We ran it, and shows it."),
        ("de", "Es regnet und https://x.org zeigt es.", "Es regnet und zeigt es."),
        # the sentence's first word is no list's name
        ("en", "Smith and https://x.org agree.", "Smith and agree."),
        ("en", "It holds. Smith and https://x.org agree.", "It holds. Smith and agree."),
        # ... nor one that opens a bracket or a quotation
        ("en", "(Smith and https://x.org agree.)", "(Smith and agree.)"),
        ("en", '"Smith and https://x.org agree."', '"Smith and agree."'),
        ("de", "(Müller und https://x.org zeigen es.)", "(Müller und zeigen es.)"),
        # one "and" stays where one goes after the link already
        ("en", "We thank Smith and https://x.org and Lee here.", "We thank Smith and Lee here."),
        # a word that went with the link keeps the join word before it
        ("en", "Data from Smith and from https://x.org here.", "Data from Smith and here."),
        # nothing after the link: `_dangling_join` as before
        ("en", "We thank Smith and https://x.org.", "We thank Smith."),
        # an abbreviation, a citation before the join word
        ("en", "We thank Dr. Smith and https://x.org here.", "We thank Dr. Smith here."),
        (
            "de",
            "Wir danken z. B. Müller und https://x.org hier.",
            "Wir danken zum Beispiel Müller hier.",
        ),
        ("en", "We thank [1] and https://x.org here.", "We thank and here."),
        # what the other steps judge on the link's removal (they read `link_removals`): a
        # citation after the link is then an aside of "Smith"; a German statistic after it
        # reads as before
        ("en", "We thank Smith and https://x.org [3] here.", "We thank Smith here."),
        ("en", "As in Smith and https://x.org (Lee, 2019) here.", "As in Smith here."),
        (
            "de",
            "Die Werte von Müller und https://x.org zeigen \u03c7\u00b2 = 3,2 hier.",
            "Die Werte von Müller zeigen Chi-Quadrat gleich 3 Komma 2 hier.",
        ),
        (
            "de",
            "Es gilt p < 0,05 und https://x.org hier.",
            "Es gilt p kleiner als 0 Komma 0 5 und hier.",
        ),
        # the known German limit: a noun has a capital too (the removed link was the clause's
        # subject, so neither reading mends it)
        (
            "de",
            "Wir messen die Daten und https://x.org zeigt sie.",
            "Wir messen die Daten zeigt sie.",
        ),
    ],
)
def test_a_join_word_before_a_removed_last_link(language: str, printed: str, said: str) -> None:
    assert read_all(printed, language) == said


def test_a_name_glued_after_a_removed_link_still_takes_the_join_word() -> None:
    """A name right after an earlier removal counts from where that removal ended, as every
    repair of the link step does, so its "and" goes with the next link (the glued "TextSmith"
    is a separate fault of the bracket removal)."""
    printed = "Text <https://a.org>Smith and https://x.org here."
    edits = LinkStep().find(make_document([(BlockKind.PARAGRAPH, printed)]), StepContext("en"))
    assert [edit.reason.endswith('"and" before it goes too (TP-07)') for edit in edits] == [
        False,
        True,
    ]


@pytest.mark.parametrize("printed", ["Text ( (Smith, 2019)) more.", "Text ([1]) more."])
def test_a_removed_nest_of_one_citation_is_named_a_bracket_of_lead_words(printed: str) -> None:
    """Where the inner citation's removal takes the whole bracket, the reason names the
    bracket as before #415, not the inner citation."""
    (edit,) = CitationStep().find(
        make_document([(BlockKind.PARAGRAPH, printed)]), StepContext("en")
    )
    assert edit.reason.startswith("bracket of lead words")


# ---- the second run over all of them -------------------------------------------------------

_PIECES = st.sampled_from(
    [
        "[1]", "[3]", "[12, p. 3]", "[12, S. 3]", "[12, pp. 3\u20135]", "[3, 4]", "and", "und",
        "or", "https://x.org", "https://x.org.", "et al.", "Fig.", "Abb.", "u. a.", "e.g.", "Smith",
        "Müller", "(Smith, 2019)", "((Smith, 2019); (Lee, 2018); Jones, 2020)",
        "((Smith, 2019); (Lee, 2020) 2021)", "(Jones, 2020; (Smith, 2019))", "in", "from",
        "We", "thank", "Between", "Then", "Dann", "the", "it", "is cited", "here", ",", ";",
        # B9 (#414, #415, #402)
        "[1], [2] and [3]", "[1], [2]", "[1], [2] or [3]", "((Smith, 2019) (Lee, 2018))",
        "((Smith, 2019) 2021)", "(see (Smith, 2019); and (Lee, 2018))",
        "(Jones, 2020; ; Lee, 2018)", "Smith and https://x.org", "Lee, and",
        # #1429
        "sowie", "((Müller, 2019) sowie (Lee, 2018))", "[2x]", "x \u2248", "x \u00d7", "x \u2260",
        "times", "x", "Table [1]; [2]",
        # #1426: citing verbs, and what makes a German one a participle or a final verb
        "extends", "cites", "erweitert", "bestätigt", "wurde", "weil", "die",
        # #1392: runs of author-year brackets, brackets side by side, a run inside a bracket
        "(Lee, 2020)", "&", "(Smith, 2019)[12]", "( [53] and (Smith, 2019) discuss it)", "show",
        # #2059: "bzw." joins as "oder" does, and the word it is read as does too
        "oder", "bzw.", "beziehungsweise", "[1] bzw. [3]", "Tabelle [1] bzw. [2]",
        # #2016: a bracket whose short form stays, its citation an aside that heads a run
        "(RNNGs; Dyer et al., 2016)",
        # #2141: one with its citation first, and a bracket that stays as printed
        "(Dyer et al., 2016; RNNGs)", "(RNN)", "and/or",
        # #2139: "and/or" joins a run as "or" does, also with spaces around the slash
        "und/oder", "and / or", "[1] and/or [3]", "[1] und/oder [3]",
    ]
)  # fmt: skip


@given(st.lists(_PIECES, min_size=1, max_size=10), st.sampled_from(["en", "de"]))
def test_the_new_shapes_read_the_same_on_a_second_run(pieces: list[str], language: str) -> None:
    text = " ".join(pieces) + "."
    # an abbreviation right before a citation that goes reads differently on a second run
    # on main already ("Fig. ((Smith, 2019); Jones, 2020) Müller", #405)
    assume(not re.search(r"(?:al|Fig|Abb|a|e\.g)\.\s+[(\[]", text))
    read_all(text, language)


# ---- #626 a nest decided by its parts; #634 a run after a label word or a sign --------------


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "((((Smith, 2019)))) is cited.", "Smith is cited."),
        ("de", "((((Müller, 2019)))) wird zitiert.", "Müller wird zitiert."),
        ("en", "It holds ((((Smith, 2019)))) here.", "It holds here."),
        ("de", "Es gilt ((((Müller, 2019)))) hier.", "Es gilt hier."),
        ("en", "It holds (see (Smith, 2019); (Lee, 2018)) here.", "It holds here."),
        ("de", "Es gilt (vgl. (Müller, 2019); (Weber, 2018)) hier.", "Es gilt hier."),
        ("en", "It holds (see (Smith, 2019); and (Lee, 2018)) here.", "It holds here."),
        ("de", "Es gilt (vgl. (Müller, 2019); und (Weber, 2018)) hier.", "Es gilt hier."),
        # words of the bracket's own between them: no nest of citations, each inner one reads
        # as it does in a sentence, the one at the bracket's end an aside
        ("en", "((Smith, 2019) foo (Lee, 2018)) is cited.", "(Smith foo) is cited."),
        ("de", "((Müller, 2019) foo (Weber, 2018)) wird zitiert.", "(Müller foo) wird zitiert."),
        # a colon or a dash sets a citation part off: as printed, as the flat form is
        ("en", "(Jones, 2020: (Smith, 2019)) is cited.", "(Jones, 2020: (Smith, 2019)) is cited."),
        (
            "en",
            "(Jones, 2020 - (Smith, 2019)) is cited.",
            "(Jones, 2020 - (Smith, 2019)) is cited.",
        ),
        (
            "de",
            "(Schmidt, 2020: (Müller, 2019)) wird zitiert.",
            "(Schmidt, 2020: (Müller, 2019)) wird zitiert.",
        ),
        (
            "de",
            "(Schmidt, 2020 \u2013 (Müller, 2019)) wird zitiert.",
            "(Schmidt, 2020 \u2013 (Müller, 2019)) wird zitiert.",
        ),
        # a slash reads "and" (D-815), "&" too
        ("en", "((Smith, 2019) / (Lee, 2018)) is cited.", "Smith and Lee is cited."),
        ("de", "((Müller, 2019) / (Weber, 2018)) wird zitiert.", "Müller und Weber wird zitiert."),
        ("en", "It holds ((Smith, 2019) / (Lee, 2018)) here.", "It holds here."),
        ("en", "((Smith, 2019) & (Lee, 2018)) is cited.", "Smith and Lee is cited."),
        ("de", "((Müller, 2019) & (Weber, 2018)) wird zitiert.", "Müller und Weber wird zitiert."),
        ("en", "((Smith, 2019) and (Lee, 2018)) is cited.", "Smith and Lee is cited."),
        (
            "de",
            "((Müller, 2019) und (Weber, 2018)) wird zitiert.",
            "Müller und Weber wird zitiert.",
        ),
        # "or" as #622 reads it: needed, once with its "or"; an aside goes whole
        ("en", "((Smith, 2019) or (Lee, 2018)) is cited.", "Smith or Lee is cited."),
        (
            "de",
            "((Müller, 2019) oder (Weber, 2018)) wird zitiert.",
            "Müller oder Weber wird zitiert.",
        ),
        ("en", "It holds ((Smith, 2019) or (Lee, 2018)) here.", "It holds here."),
        ("de", "Es gilt ((Müller, 2019) oder (Weber, 2018)) hier.", "Es gilt hier."),
        # "and" and "or" mixed: each join word where it is printed, as #1255 reads numbers
        (
            "en",
            "((Smith, 2019) and (Lee, 2018) or (Kim, 2017)) is cited.",
            "Smith and Lee or Kim is cited.",
        ),
        (
            "de",
            "((Müller, 2019) und (Weber, 2018) oder (Kim, 2017)) wird zitiert.",
            "Müller und Weber oder Kim wird zitiert.",
        ),
        (
            "en",
            "((Smith, 2019); (Lee, 2018) or (Kim, 2017)) is cited.",
            "Smith, Lee or Kim is cited.",
        ),
        # "and/or" reads as printed; a join word in any case joins
        (
            "en",
            "((Smith, 2019) and/or (Lee, 2018)) is cited.",
            "Smith and/or Lee is cited.",
        ),
        (
            "de",
            "((Müller, 2019) und/oder (Weber, 2018)) wird zitiert.",
            "Müller und/oder Weber wird zitiert.",
        ),
        ("en", "((Smith, 2019) Or (Lee, 2018)) is cited.", "Smith or Lee is cited."),
        # a join with no item after it makes no nest: read as on main (#1429)
        ("en", "It holds ((Smith, 2019) and) here.", "It holds (Smith and) here."),
        # a flat part beside an inner bracket after lead words, as its flat form reads
        ("en", "(see (Smith, 2019); Jones, 2020) is cited.", "Smith and Jones is cited."),
        (
            "de",
            "(vgl. (Müller, 2019); Schmidt, 2020) wird zitiert.",
            "Müller und Schmidt wird zitiert.",
        ),
        (
            "en",
            "(see (Smith, 2019; Lee, 2020); Jones, 2020) is cited.",
            "Smith, Lee and Jones is cited.",
        ),
        (
            "de",
            "(vgl. (Müller, 2019; Weber, 2020); Schmidt, 2020) wird zitiert.",
            "Müller, Weber und Schmidt wird zitiert.",
        ),
        ("en", "(see (Smith, 2019), Jones, 2020) is cited.", "Smith and Jones is cited."),
        (
            "de",
            "(vgl. (Müller, 2019), Schmidt, 2020) wird zitiert.",
            "Müller und Schmidt wird zitiert.",
        ),
        ("en", "It holds (see (Smith, 2019), Jones, 2020) here.", "It holds here."),
        # a nest the sentence needs after "by"/"bei" names them too
        ("en", "As shown by ((Smith, 2019) / (Lee, 2018)).", "As shown by Smith and Lee."),
        (
            "de",
            "Wie bei ((Müller, 2019) und (Weber, 2018)) gezeigt.",
            "Wie bei Müller und Weber gezeigt.",
        ),
    ],
)
def test_a_nest_of_citations_is_decided_by_its_parts(
    language: str, printed: str, said: str
) -> None:
    """#626 ruling: where every item of a nest is a citation, the nest is decided by its
    parts, not by its flat form; no half-read citation and no orphaned mark remains."""
    assert read_all(printed, language) == said


# a slash alone between words: "Table / [1] Table." reads "Table and Table." on both runs,
# judged past the citation that goes (#1422)
_RISKY = st.sampled_from(
    [
        "Table", "Tabelle", "Eq.", "x =", "x <", "y ∈", "50%", "CI [1, 3] and [12]",
        "KI [1, 3] und [12]", "holds", "It", "/",
        "[1]", "[2]", "[3]", "[1, 3]", "[12]", "[1]\u2013[3]", "[12, p. 3]", "[MH17]", ",", "and",
        "und", "or", "oder", "&", ";", ":", "-", "see", "vgl.", "foo", "is cited",
        "wird zitiert", "here", "(Smith, 2019)", "(Müller, 2019)", "(Smith, 2019; Lee, 2020)",
        "((Smith, 2019))", "((((Smith, 2019))))", "((Smith, 2019) / (Lee, 2018))",
        "((Smith, 2019) or (Lee, 2018))", "(see (Smith, 2019); Jones, 2020)",
        "(Jones, 2020: (Smith, 2019))", "(see (Smith, 2019), Jones, 2020)", "(", ")",
        # brackets a later step reads inside a kept run (#634)
        # "[2x]" after a sign only: alone it reads "reference 2x", then "2 times" (#1429)
        "[1\u20133]", "[1-3]", "x = [2x]", "[1, 2\u20134]", "[1, pp. 3-5]", "x \u2264", "50 %",
        "((Smith, 2019) and/or (Lee, 2018))", "((Smith, 2019) Or (Lee, 2018))",
        # #1426
        "extends", "confirms", "erweitert", "zitiert", "wurde", "dass",
    ]
)  # fmt: skip


@given(st.lists(_RISKY, min_size=1, max_size=10), st.sampled_from(["en", "de"]))
# a sign before a nest the citations step removes with the join word before it (#1853)
@example(pieces=["x =", "and", "((Smith, 2019) and/or (Lee, 2018))", "and"], language="en")
# ... and before "&", which is no word: a second run finds the join word after it (#1896)
@example(pieces=["x =", "&", "[1]", "and"], language="en")
# a slash between words before a citation that goes (#1422)
@example(pieces=["Table", "/", "[1]", "Table"], language="en")
@example(pieces=["Tabelle", "/", "[1]", "Tabelle"], language="de")
# a label abbreviation before a citation that goes, then a slash: the citation's bracket is no
# label, so "Eq." stays and the slash too, as a second run reads "Eq. / Table" (#2000)
@example(pieces=["Eq.", "((Smith, 2019) and/or (Lee, 2018))", "/", "Table"], language="en")
@example(pieces=["Eq.", "(Smith, 2019)", "/", "Table"], language="en")
# a comparison sign before a citation that goes, then a slash: the sign is judged on what
# follows the citation, so it stays as the slash does, as a second run reads "x ≤ / Table"
# (#2183)
@example(pieces=["x ≤", "(Smith, 2019)", "/", "Table"], language="en")
# a citation read in words after a bracket and a space keeps that space, so a second run sees
# no "(reference" glued to the bracket and leaves "Eq." before it as printed (#2131)
@example(pieces=["Eq.", "(", "[1]", "x ="], language="en")
def test_label_words_signs_runs_and_nests_read_the_same_on_a_second_run(
    pieces: list[str], language: str
) -> None:
    """#634, #626: the pieces of both rules side by side; `read_all` checks the second run."""
    text = " ".join(pieces) + "."
    # an abbreviation right before a citation that goes reads differently on a second run
    # on main already ("Fig. ((Smith, 2019); Jones, 2020) Müller", #405)
    assume(not re.search(r"vgl\.\s+[(\[]", text))
    read_all(text, language)


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "x = and ((Smith, 2019) and/or (Lee, 2018)) and.", "x equals and."),
        ("en", "It holds x = and (Smith, 2019) and y here.", "It holds x equals and y here."),
        ("en", "It holds x < and (Smith, 2019) and 3 here.", "It holds x less than and 3 here."),
        ("en", "x ≤ or (Smith, 2019) or y here.", "x less than or equal to or y here."),
        ("en", "It holds A ⇒ and (Smith, 2019) and B here.", "It holds A implies and B here."),
        ("en", "It holds x = and https://x.org/a and y here.", "It holds x equals and y here."),
        ("de", "Es gilt x = und (Smith, 2019) und y hier.", "Es gilt x gleich und y hier."),
        # "&" is a join word too, though no word: the sign before it is read as before "and"
        ("en", "x = & [1] and.", "x equals and."),
        ("en", "It holds x < & (Smith, 2019) and 3 here.", "It holds x less than and 3 here."),
        ("en", "It holds A ⇒ & [1] and B here.", "It holds A implies and B here."),
        ("en", "It holds A ⇒ & (Smith, 2019) & B here.", "It holds A implies & B here."),
        ("de", "Es gilt x = & [1] und y hier.", "Es gilt x gleich und y hier."),
        ("de", "Es gilt A ⇒ & [1] und B hier.", "Es gilt A daraus folgt und B hier."),
        # the arrow named in prose stays as printed, as before the join word a second run
        # finds there
        ("en", "The arrow ⇒ & [1] and B here.", "The arrow ⇒ and B here."),
    ],
)  # fmt: skip
def test_a_sign_before_a_removal_that_takes_its_join_word_is_read_on_both_runs(
    language: str, printed: str, said: str
) -> None:
    """#1853: the citations or links step removes the join word after a sign with the
    citation or link after it ("and (Smith, 2019)" between two "and"); the sign is judged
    past that removal, as a second run sees it, and its reading is not set aside for it."""
    assert read_all(printed, language) == said


_SIGNS_A_STEP_READS = ["x ≈", "x \u00d7", "x ≠"]  # #1429
_HEADS = {
    "en": ["Table", "Eq.", "x =", "x <", "x ≤", "y ∈", "50%", "It holds", *_SIGNS_A_STEP_READS],
    "de": ["Tabelle", "Gl.", "x =", "x <", "x ≤", "y ∈", "50 %", "Es gilt", *_SIGNS_A_STEP_READS],
}
_JOINS = {
    "en": [", ", " and ", ", and ", " or ", "\u2013", "; "],
    "de": [", ", " und ", ", und ", " oder ", "\u2013", "; "],
}
_HELD = st.sampled_from(
    ["1", "2", "12", "1-3", "2\u20134", "1, 2\u20134", "2x", "1, pp. 3-5", "1, 3", "MH17"]
)


@st.composite
def _kept_runs(draw: st.DrawFn) -> tuple[str, str]:
    """A head that makes its run no citation (a label word, a sign, a percentage, a word the
    first bracket is glued to), then a run of brackets, some holding what a later step reads
    ("1-3", "2x")."""
    language = draw(st.sampled_from(["en", "de"]))
    head = draw(st.sampled_from(_HEADS[language]))
    held = draw(st.lists(_HELD, min_size=2, max_size=5))
    joins = [draw(st.sampled_from(_JOINS[language])) for _ in held[1:]]
    run = f"[{held[0]}]" + "".join(
        f"{join}[{item}]" for join, item in zip(joins, held[1:], strict=True)
    )
    gap = "" if head in ("It holds", "Es gilt") else " "  # "holds[1]": glued to the word
    return f"{head}{gap}{run} here.", language


@given(_kept_runs())
def test_a_kept_run_reads_the_same_on_a_second_run_whatever_its_brackets_hold(
    case: tuple[str, str],
) -> None:
    """#634: a run kept as printed is judged on its joins alone, so a bracket another step
    reads on the first run ("[1-3]" as "[1 to 3]") keeps the run on the second; the pieces
    one by one in the property above missed that (c0c1844)."""
    text, language = case
    read_all(text, language)


# ---- #2151 ";" between citations ends a clause or joins them, and loses none -----------------


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        # after a reference word, a page and a word that needs its citation
        ("en", "Refs. [1]; [2] show it.", "References 1 and 2 show it."),
        (
            "en",
            "In [1, p. 3]; [2], it holds.",
            "In reference 1, page 3, and reference 2, it holds.",
        ),
        ("en", "Both (Smith, 2019); [2] show it.", "Both Smith; reference 2 show it."),
        # a run whose list holds no key and no page with "or" is a subject as a whole
        (
            "en",
            "[1]; [2, p. 3] or [4] show it.",
            "Reference 1; reference 2, page 3 or reference 4 show it.",
        ),
        ("en", "[1]; [2] (Smith, 2019) show it.", "Reference 1; reference 2, Smith show it."),
        # judged past the removals before it, and apart from the ";" they leave
        ("en", "(see [1]) [2]; [3] show it.", "Reference 2; reference 3 show it."),
        ("en", "Yes. (see [5])[1]; [2] show it.", "Yes. Reference 1; reference 2 show it."),
        ("en", "It holds; (see [5])[1], [2] show it.", "It holds; references 1 and 2 show it."),
        (
            "en",
            "It holds; (see [5])[1] (Smith, 2019) show it.",
            "It holds; reference 1, Smith show it.",
        ),
        ("en", "It holds (see [1]); [2] shows more.", "It holds; reference 2 shows more."),
        ("en", "It holds [1]; [2] https://x.org shows it.", "It holds; reference 2 shows it."),
        # a bracket that keeps text stays with its ";"
        ("en", "It holds [1]; (RNNGs; Lee, 2020) here.", "It holds; (RNNGs) here."),
        # ... but none is left at the start of a sentence
        ("en", "[1]; (RNNGs; Lee, 2020) show it.", "(RNNGs) show it."),
        # aside to its end, a label's numbers, an interval: unchanged
        ("en", "It holds [1]; [2]; [3], as said.", "It holds; as said."),
        ("en", "It holds [1]; (Smith, 2019).", "It holds."),
        ("en", "x = [1]; [2] holds.", "x equals [1]; [2] holds."),
        ("en", "Between [1, 3]; [2], it lies.", "Between [1, 3]; it lies."),
        (
            "de",
            "Zwischen [3]; [4] 5 und 7 K gilt es.",
            "Zwischen Quelle 3; 5 und 7 Kelvin gilt es.",
        ),
    ],
)
def test_a_semicolon_between_citations_loses_no_subject(
    language: str, printed: str, said: str
) -> None:
    assert read_all(printed, language) == said


_SEMICOLON_PIECES = st.sampled_from(
    [
        "[1]", "[2]", "[3, 4]", "[5, p. 3]", "(Smith, 2019)", "(Lee, 2020)", "(see [6])",
        "(RNN)", "(RNNGs; Kim, 2018)", ";", ";", ";", ",", "and", "or", "in", "it holds",
        "shows", ". Then", "https://x.org", "both", "(", ")", "However,", "in contrast,",
        "recently,", "As in", "see", "the", "Refs.", "In 2019,", "in Rome", "unlike", "in turn",
    ]
)  # fmt: skip


@given(st.lists(_SEMICOLON_PIECES, min_size=2, max_size=9), st.sampled_from([" ", ""]))
@example(["[1]", ";", "[2]", "shows"], " ")
@example(["it holds", "in", "[1]", ";", "[2]", "shows"], " ")
@example(["it holds", "[1]", ";", "However,", "(see [6])", "[2]", "shows"], " ")
@example(["unlike", "[1]", ",", "[2]", "shows"], " ")
@example(["In 2019,", "in Rome", "[1]", ",", "[2]", "in turn", "shows"], " ")
def test_semicolons_between_citations_read_the_same_on_a_second_run(
    pieces: list[str], glue: str
) -> None:
    text = "".join(
        piece if piece in (";", ",", ". Then") else (glue if piece[0] in "[(" else " ") + piece
        for piece in pieces
    ).strip()
    read_all(text)


# ---- #2580, #2581 a clause keeps its subject after a comma word and after a needed citation --


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("en", "It holds (however, [2] disagrees).", "It holds (however, reference 2 disagrees)."),
        ("en", "Surprisingly, [2] disagrees.", "Surprisingly, reference 2 disagrees."),
        ("en", "However, (see [1]) [2] disagrees.", "However, reference 2 disagrees."),
        ("en", "However, [2] https://x.org disagrees.", "However, reference 2 disagrees."),
        ("en", "However, [1, p. 3] disagrees.", "However, reference 1, page 3 disagrees."),
        ("en", "However, [1]; (Smith, 2019) disagree.", "However, reference 1; Smith disagree."),
        ("en", "However, [2].", "However."),
        ("en", "In Italy, [2] disagrees.", "In Italy, reference 2 disagrees."),
        (
            "en",
            "This is shown in [1, p. 3]; [2] shows more.",
            "This is shown in reference 1, page 3; reference 2 shows more.",
        ),
        (
            "en",
            "This is shown in (Smith, 2019); [2] shows more.",
            "This is shown in Smith; reference 2 shows more.",
        ),
        (
            "en",
            "This is shown in [1]; (Smith, 2019) shows more.",
            "This is shown in reference 1; Smith shows more.",
        ),
        (
            "en",
            "We compare it (as in [1]; [2] for images).",
            "We compare it (as in references 1 and 2 for images).",
        ),
        ("de", "Allerdings, [2] wir gehen.", "Allerdings, wir gehen."),
        # after an opening phrase (#2591)
        ("en", "Sunny Italy, [2] disagrees.", "Sunny Italy, disagrees."),
        ("en", "It holds (in 2019, [2] showed it).", "It holds (in 2019, reference 2 showed it)."),
        ("en", "In 2019, [1]; [2] showed this.", "In 2019, references 1 and 2 showed this."),
        ("en", "In 2019, [2] https://x.org showed it.", "In 2019, reference 2 showed it."),
        ("en", "https://x.org In 2019, [2] showed it.", "In 2019, reference 2 showed it."),
        (
            "en",
            "In Rome (the old town), [2] showed it.",
            "In Rome (the old town), reference 2 showed it.",
        ),
        ("en", "In May, 2019, [2] showed it.", "In May, 2019, reference 2 showed it."),
        ("en", "In 2019, Smith, [2] showed it.", "In 2019, Smith, showed it."),
        ("en", "We live in Rome. The noise, [2] grows.", "We live in Rome. The noise, grows."),
        ("en", "In Rome it rains. The noise, [2] grows.", "In Rome it rains. The noise, grows."),
        ("en", "In Rome: noise, [2] grows.", "In Rome: noise, grows."),
        ("en", "However, [2] in turn we see.", "However, in turn we see."),
        (
            "en",
            "Unlike [1, p. 3], [2] shows it.",
            "Unlike reference 1, page 3, reference 2 shows it.",
        ),
        (
            "en",
            "In contrast to [1], (Lee, 2018) shows it.",
            "In contrast to reference 1, Lee shows it.",
        ),
        (
            "en",
            "Unlike [1] or [2], [3] shows it.",
            "Unlike references 1 or 2, reference 3 shows it.",
        ),
        # after a conjunction (#2597)
        ("en", "It holds (because [1] uses ice).", "It holds (because reference 1 uses ice)."),
        (
            "en",
            "The model that [2] proposed is old.",
            "The model that reference 2 proposed is old.",
        ),
        ("en", "It differs in that [2] uses ice.", "It differs in that reference 2 uses ice."),
        ("en", "It grows for a while [2] always.", "It grows for a while always."),
        ("en", "It holds as [1, p. 3] shows.", "It holds as reference 1, page 3 shows."),
        ("en", "It holds if [1, p. 3] agrees.", "It holds if reference 1, page 3 agrees."),
        ("en", "It holds if (see [1]) [2] agrees.", "It holds if reference 2 agrees."),
        ("en", "It holds if [1]\u2013[3] agree.", "It holds if references 1 to 3 agree."),
        (
            "en",
            "It holds because in [1]; [2] we see it.",
            "It holds because in references 1 and 2 we see it.",
        ),
        ("en", "It grows [1, p. 3], and [2] agrees.", "It grows, and reference 2 agrees."),
        ("en", "Table [1], and [2] show it.", "Table [1], and [2] show it."),
        # a link that goes is not the next word
        ("en", "It holds if [2] https://x.org agrees.", "It holds if reference 2 agrees."),
        ("en", "It holds if [2] https://x.org the ice melts.", "It holds if the ice melts."),
        ("en", "However, [2] https://x.org we see it.", "However, we see it."),
        ("en", "However, [4] x is the mass.", "However, x is the mass."),
        ("de", "Es gilt, dass [1]; [2] dies zeigen.", "Es gilt, dass Quellen 1 und 2 dies zeigen."),
        ("de", "Es gilt, dass [2] es zeigt.", "Es gilt, dass Quelle 2 es zeigt."),
        ("de", "Es gilt, dass [2] 3 kg wiegt.", "Es gilt, dass 3 Kilogramm wiegt."),
    ],
)
def test_a_clause_keeps_the_citation_that_is_its_subject(
    language: str, printed: str, said: str
) -> None:
    assert read_all(printed, language) == said
