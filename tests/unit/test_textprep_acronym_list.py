"""The pronunciation list of the acronyms step (#346, #1704, folds in #296): `[said]` acronyms
researchers say as words are given the spelling that makes the voice say them so ("BERT" as
"Bert") wherever they are said short, defined or not; `[spelled]` forms the voice would say
as ordinary words (WEIRD, SMART, AIM) are said with dots where the paper defines them, and in
full wherever a use can be said in full. The list holds no meanings."""

from __future__ import annotations

import pytest

from sci2audio.core import BlockKind, EditKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.testing.regression import render
from sci2audio.textprep import Status, StepContext, StepRun, choose_expansions, run_steps
from sci2audio.textprep.acronyms import AcronymStep, dotted
from sci2audio.textprep.readings import readings_of
from sci2audio.textprep.wordlists import AcronymList, acronym_list, parse_acronyms

P = BlockKind.PARAGRAPH
STEP = AcronymStep()
WEIRD = "Western Educated Industrialized Rich Democratic (WEIRD)"


def run_of(*texts: str, language: str = "en") -> StepRun:
    document = make_document([(P, text) for text in texts], language)
    return run_steps(document, StepContext(language), strict=True)


def read(text: str, language: str = "en") -> str:
    (line,) = render(run_of(text, language=language))
    return line


def both_runs(*texts: str, language: str = "en") -> tuple[list[str], list[str]]:
    document = make_document([(P, text) for text in texts], language)
    context = StepContext(language)
    first = run_steps(document, context, strict=True)
    second = run_steps(rebuilt_from_script(document, first.script()), context, strict=True)
    return render(first), render(second)


# --- the list -------------------------------------------------------------------------------


def test_the_shipped_lists_hold_the_measured_entries() -> None:
    english, german = acronym_list("en"), acronym_list("de-AT")
    assert english.said["BERT"] == "Bert"
    assert {"WEIRD", "SMART", "AIM"} <= english.spelled
    assert {"WEIRD", "SMART", "AIM", "UWG"} <= german.spelled
    assert "BERT" not in german.said  # the German voice says "Bert" already
    assert acronym_list("fr") == AcronymList({}, frozenset())


def test_a_said_entry_is_a_spelling_and_never_a_meaning() -> None:
    for language in ("en", "de"):
        for short, said in acronym_list(language).said.items():
            # one word, not in capitals, about the short form's size: a spelling, never a
            # long form
            assert said.isalpha(), short
            assert not said.isupper(), short
            assert len(said) <= len(short) + 3, short


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[said]\nBERT = 'Bert'\n[spelled]\nforms = ['WEIRD']\nextra = 1\n", "unknown keys"),
        ("[said]\nBERT = 'Bidirectional Encoder'\n", "one word"),
        ("[said]\nBERT = 'BERT'\n", "one word"),
        ("[said]\nBert = 'Bert'\n", "capital letters"),
        ("[said]\nB = 'Be'\n", "capital letters"),
        ("[spelled]\nforms = ['Weird']\n", "capital letters"),
        ("[spelled]\nforms = ['WEIRD', 'WEIRD']\n", "listed twice"),
        ("[said]\nWEIRD = 'Weird'\n[spelled]\nforms = ['WEIRD']\n", "listed twice"),
        ("[words]\n", "unknown keys"),
        ("[said\n", "acronyms.toml"),
    ],
)
def test_a_broken_list_names_the_file_and_the_entry(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_acronyms("textprep/data/en/acronyms.toml", text)


def test_a_dotted_form_has_a_dot_between_its_letters() -> None:
    assert dotted("WEIRD") == "W.E.I.R.D"
    assert dotted("AIM") == "A.I.M"


# --- [said]: wherever the form is said short ------------------------------------------------


GLUED = "RoBERTa, mBERT, BERTScore, BERT2, BERT.py and BERT/GPT stay."


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("We fine-tune BERT on the data.", "We fine-tune Bert on the data."),
        (
            "BERT's layers, two BERTs and BERT-based models.",
            "Bert's layers, two Berts and Bert-based models.",
        ),
        ("A BERT model.", "A Bert model."),
        (GLUED, GLUED),  # not a word of its own: read as printed
        ("Bert and bert stay.", "Bert and bert stay."),
    ],
)
def test_a_said_form_the_paper_does_not_define_is_said_as_a_word(printed: str, said: str) -> None:
    assert read(printed) == said


def test_a_said_form_is_one_replace_edit_over_its_printed_form_with_a_reason() -> None:
    text = "We use BERTs."
    document = make_document([(P, text)], "en")
    (edit,) = STEP.find(document, StepContext("en"))
    assert (edit.kind, text[edit.span.start : edit.span.end], edit.replacement) == (
        EditKind.REPLACE,
        "BERTs",
        "Berts",
    )
    assert edit.reason == '"BERTs" is said "Berts", as researchers say it'


def test_a_defined_said_form_is_said_as_a_word_at_its_bridge() -> None:
    text = "Big Encoder Representing Text (BERT) is used. BERT works."
    assert read(text) == (
        "Big Encoder Representing Text, abbreviated as Bert, is used. "
        "Big Encoder Representing Text works."
    )
    first = "BERT (Big Encoder Representing Text) is used."
    assert read(first) == ("Bert, short for Big Encoder Representing Text, is used.")


def test_a_said_form_inside_a_long_form_is_said_as_a_word_in_both_runs() -> None:
    first, second = both_runs("A BERT Score Metric (BSM) is used. The BSM works.")
    assert (
        first
        == second
        == ["A Bert Score Metric, abbreviated as BSM, is used. The Bert Score Metric works."]
    )


def test_a_said_form_kept_short_is_said_as_a_word() -> None:
    run = run_of("Big Encoder Representing Text (BERT) is used. BERT works. A BERT is small.")
    chosen = choose_expansions(run, [range(0, 1)])
    assert render(chosen) == [
        "Big Encoder Representing Text, abbreviated as Bert, is used. Bert works. A Bert is small."
    ]
    kept = chosen.edits(Status.KEPT_SHORT)
    assert [chosen.document.text_of(edit.span) for edit in kept] == ["BERT", "A BERT"]
    respelled = [edit for edit in chosen.accepted if edit.replacement == "Bert"]
    assert [chosen.document.text_of(edit.span) for edit in respelled] == ["BERT", "BERT"]
    # the script after the choice reads the same in a second run
    again = run_steps(rebuilt_from_script(run.document, chosen.script()), StepContext("en"))
    assert render(again) == render(chosen)


def test_a_said_form_is_no_hearing_of_a_term() -> None:
    run = run_of("BERT is ours.", "Big Encoder Representing Text (BERT) is used. BERT works.")
    chosen = choose_expansions(run, [range(0, 2)])
    # the use before the definition is the first hearing; the respelling counts as nothing
    assert render(chosen)[0] == "Big Encoder Representing Text is ours."
    assert render(chosen)[1].endswith("is used. Bert works.")


def test_switched_off_a_said_form_is_read_as_printed() -> None:
    document = make_document([(P, "We use BERT.")], "en")
    context = StepContext("en")
    from sci2audio.textprep import Category

    off = run_steps(document, context, switched_off={Category.ACRONYMS}, strict=True)
    assert render(off) == ["We use BERT."]


# --- [spelled]: a defined term the voice would say as a word --------------------------------


def test_a_defined_spelled_term_is_dotted_at_its_bridge_and_said_in_full_at_each_use() -> None:
    first, second = both_runs(f"We study {WEIRD} people. WEIRD samples are rare. A WEIRD one.")
    assert (
        first
        == second
        == [
            "We study Western Educated Industrialized Rich Democratic, abbreviated as W.E.I.R.D, "
            "people. Western Educated Industrialized Rich Democratic samples are rare. "
            "A Western Educated Industrialized Rich Democratic one."
        ]
    )


def test_a_dotted_bridge_before_a_full_stop_says_no_second_dot() -> None:
    assert read(f"We study {WEIRD}. Yes.") == (
        "We study Western Educated Industrialized Rich Democratic, abbreviated as W.E.I.R.D. Yes."
    )


def test_a_dotted_short_form_before_its_long_form_is_dotted() -> None:
    first, second = both_runs("WEIRD (Western Educated Industrialized Rich Democratic) people.")
    assert (
        first
        == second
        == ["W.E.I.R.D, short for Western Educated Industrialized Rich Democratic, people."]
    )


def test_a_defined_spelled_term_is_never_kept_short() -> None:
    run = run_of(f"We study {WEIRD} people. WEIRD samples. The WEIRD ones.", "WEIRD again.")
    for scope in ("chapter", "audiobook"):
        chosen = choose_expansions(run, [range(0, 1), range(1, 2)], scope=scope)
        assert not chosen.edits(Status.KEPT_SHORT)
        assert render(chosen) == render(run)


def test_a_use_that_cannot_be_said_in_full_is_dotted() -> None:
    # two long forms: no use is said in full; a plural ending no rule is sure of
    text = (
        f"{WEIRD} and Wild Extra Iconic Robust Data (WEIRD) differ. WEIRD is odd, the WEIRD's "
        "ends and the WEIRDs too."
    )
    first, second = both_runs(text)
    assert (
        first
        == second
        == [
            "Western Educated Industrialized Rich Democratic, abbreviated as W.E.I.R.D, and Wild "
            "Extra Iconic Robust Data, abbreviated as W.E.I.R.D, differ. W.E.I.R.D is odd, the "
            "W.E.I.R.D's ends and the W.E.I.R.D's too."
        ]
    )


def test_a_german_spelled_term_is_dotted_where_it_is_not_said_in_full() -> None:
    text = "Wir nutzen Allgemeine-Index-Methode (AIM). Die AIM hilft, des AIM wegen und AIMs."
    first, second = both_runs(text, language="de")
    assert (
        first
        == second
        == [
            "Wir nutzen Allgemeine-Index-Methode, kurz A.I.M. Die Allgemeine-Index-Methode hilft, "
            "des A.I.M wegen und A.I.Ms."
        ]
    )


@pytest.mark.parametrize(
    ("printed", "language"),
    [
        ("WEIRD samples and SMART goals AIM high.", "en"),
        ("A LEGAL NOTE in PLOS ONE.", "en"),
        ("Das UWG und die WEIRD Studie.", "de"),
    ],
)
def test_a_spelled_form_the_paper_does_not_define_is_read_as_printed(
    printed: str, language: str
) -> None:
    assert read(printed, language) == printed


def test_the_readings_of_a_block_that_stands_alone_hold_the_respellings() -> None:
    text = f"We study {WEIRD} with BERT."
    found = readings_of("acronyms", text, "en")
    assert [r.words for r in found] == [", abbreviated as W.E.I.R.D,", "Bert"]
