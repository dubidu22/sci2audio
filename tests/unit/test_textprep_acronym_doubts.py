"""The acronyms step's doubt (#1707): a loose definition may be a definition.

A short form whose letters come from inside a word of the long form ("Strafgesetzbuch
(StGB)", "eXtensible Markup Language (XML)"), or a bracket that holds more than the short
form ("(SVM classifier)"), defines nothing by the strict rule and is read as printed. The step
reports it as a doubt over the long form and its bracket: a) not a definition, the rule's own
choice; b) a definition, which adds only the bridge at that spot. No use is said in full from
a loose definition, so every option's edits stay inside the span (ruling of 5 Dec 2026)."""

from __future__ import annotations

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from sci2audio.core import BlockKind, Document, Edit
from sci2audio.testing import check_text_step, make_document, rebuilt_from_script
from sci2audio.testing.regression import render
from sci2audio.textprep import Doubt, StepContext, run_steps, spoken_text
from sci2audio.textprep.acronyms import AcronymStep

STEP = AcronymStep()
KIND = "loose-definition"
NOT_A_DEFINITION = "not a definition, read as printed"

# printed, language, the doubt's span, the paragraph read with option b
CHOSEN = [
    (
        "We store it in eXtensible Markup Language (XML) files. The XML file is small.",
        "en",
        "eXtensible Markup Language (XML)",
        "We store it in eXtensible Markup Language, abbreviated as XML, files. "
        "The XML file is small.",
    ),
    (
        "We use the Natural Language Toolkit (NLTK). The NLTK is free.",
        "en",
        "Natural Language Toolkit (NLTK)",
        "We use the Natural Language Toolkit, abbreviated as NLTK. The NLTK is free.",
    ),
    (
        "A Convolutional Network (ConvNet) is used. The ConvNet is large.",
        "en",
        "Convolutional Network (ConvNet)",
        "A Convolutional Network, abbreviated as ConvNet, is used. The ConvNet is large.",
    ),
    (
        "XML (eXtensible Markup Language) is used. We like XML.",
        "en",
        "XML (eXtensible Markup Language)",
        "XML, short for eXtensible Markup Language, is used. We like XML.",
    ),
    (
        "We train a Support Vector Machine (SVM classifier) on it. The SVM is fast.",
        "en",
        "Support Vector Machine (SVM classifier)",
        "We train a Support Vector Machine, abbreviated as SVM classifier, on it. The SVM is fast.",
    ),
    (
        "Nach dem Strafgesetzbuch (StGB) ist das StGB alt.",
        "de",
        "Strafgesetzbuch (StGB)",
        "Nach dem Strafgesetzbuch, kurz StGB, ist das StGB alt.",
    ),
    (
        "Die Datenschutz-Grundverordnung (DSGVO) gilt. Die DSGVO ist neu.",
        "de",
        "Datenschutz-Grundverordnung (DSGVO)",
        "Die Datenschutz-Grundverordnung, kurz DSGVO, gilt. Die DSGVO ist neu.",
    ),
    (
        "Das Telemediengesetz (TMG; siehe unten) gilt.",
        "de",
        "Telemediengesetz (TMG; siehe unten)",
        "Das Telemediengesetz, kurz TMG; siehe unten, gilt.",
    ),
    (
        "Laut StGB (Strafgesetzbuch) ist das so.",
        "de",
        "StGB (Strafgesetzbuch)",
        "Laut StGB, kurz für Strafgesetzbuch, ist das so.",
    ),
    # a short form of two letter groups joined by a hyphen, its letters loosely in order (#1974)
    (
        "We propose LeGo-BiO (Lower-level Agnostic Bilevel Optimization), a method.",
        "en",
        "LeGo-BiO (Lower-level Agnostic Bilevel Optimization)",
        "We propose LeGo-BiO, short for Lower-level Agnostic Bilevel Optimization, a method.",
    ),
    (
        "We propose Lower-level Agnostic Bilevel Optimization (LeGo-BiO), a method.",
        "en",
        "Lower-level Agnostic Bilevel Optimization (LeGo-BiO)",
        "We propose Lower-level Agnostic Bilevel Optimization, abbreviated as LeGo-BiO, a method.",
    ),
]


def document(text: str, language: str = "en") -> Document:
    return make_document([(BlockKind.PARAGRAPH, text)], language)


def doubts(text: str, language: str = "en") -> tuple[Doubt, ...]:
    return STEP.examine(document(text, language), StepContext(language)).doubts


def chosen(text: str, option: str, language: str = "en") -> list[Edit]:
    """The step's edits with `option` chosen for the text's one doubt."""
    (doubt,) = doubts(text, language)
    context = StepContext(language, choices=((doubt.id, option),))
    found = STEP.examine(document(text, language), context)
    assert found.doubts == doubts(text, language)
    assert found.edits == STEP.find(document(text, language), context)
    return found.edits


def as_today(text: str, language: str = "en") -> list[Edit]:
    return STEP.find(document(text, language), StepContext(language))


def spot_read(text: str, language: str) -> str:
    """The doubt's span read with option b's edits."""
    (doubt,) = doubts(text, language)
    start, end = doubt.span.start, doubt.span.end
    read = text[start:end]
    for edit in sorted(chosen(text, "b", language), key=lambda e: -e.span.start):
        at, to = edit.span.start - start, edit.span.end - start
        read = read[:at] + (edit.replacement or "") + read[to:]
    return read


def runs(text: str, language: str, choices: tuple[tuple[str, str], ...]) -> tuple[str, str]:
    """The paragraph read by the chain of built-in steps with these stored answers, and read
    again by a second run over that script, which knows no answer (D-577)."""
    paper = document(text, language)
    first = run_steps(paper, StepContext(language, choices=choices), strict=True)
    second = run_steps(
        rebuilt_from_script(paper, first.script()), StepContext(language), strict=True
    )
    ((once,), (twice,)) = render(first), render(second)
    return once, twice


@pytest.mark.parametrize(("printed", "language", "spot", "said"), CHOSEN)
def test_a_loose_definition_is_a_doubt_whose_rule_reads_it_as_printed(
    printed: str, language: str, spot: str, said: str
) -> None:
    (doubt,) = doubts(printed, language)
    assert (doubt.step, doubt.kind, doubt.rule) == ("acronyms", KIND, "a")
    assert printed[doubt.span.start : doubt.span.end] == spot
    assert doubt.id == f"acronyms:{KIND}:0:{doubt.span.start}-{doubt.span.end}"
    assert [option.id for option in doubt.options] == ["a", "b"]
    assert doubt.options[0].label == NOT_A_DEFINITION
    assert doubt.options[1].label == f'a definition, read as "{spot_read(printed, language)}"'
    assert as_today(printed, language) == chosen(printed, "a", language)


@pytest.mark.parametrize(("printed", "language", "spot", "said"), CHOSEN)
def test_both_runs_read_a_loose_definition_as_the_choice_says(
    printed: str, language: str, spot: str, said: str
) -> None:
    (doubt,) = doubts(printed, language)
    assert runs(printed, language, ()) == (printed, printed)
    assert runs(printed, language, ((doubt.id, "a"),)) == (printed, printed)
    assert runs(printed, language, ((doubt.id, "b"),)) == (said, said)


@pytest.mark.parametrize(("printed", "language", "spot", "said"), CHOSEN)
def test_a_chosen_loose_definition_edits_only_inside_its_span(
    printed: str, language: str, spot: str, said: str
) -> None:
    (doubt,) = doubts(printed, language)
    edits = chosen(printed, "b", language)
    assert edits
    assert all(doubt.span.start <= e.span.start and e.span.end <= doubt.span.end for e in edits)
    assert [e for e in edits if e not in as_today(printed, language)] == edits


def test_the_option_b_label_says_the_bridge_as_read() -> None:
    (doubt,) = doubts("Nach dem Strafgesetzbuch (StGB) ist das StGB alt.", "de")
    assert doubt.question == 'Does "(StGB)" define the short form "StGB"?'
    assert doubt.options[1].label == 'a definition, read as "Strafgesetzbuch, kurz StGB,"'
    (doubt,) = doubts("XML (eXtensible Markup Language) is used.")
    assert doubt.question == 'Does "(eXtensible Markup Language)" define the short form "XML"?'
    assert doubt.options[1].label == (
        'a definition, read as "XML, short for eXtensible Markup Language,"'
    )


@pytest.mark.parametrize(
    ("printed", "language"),
    [
        ("We train a Multi-Layer Perceptron (MLP). The MLP has two layers.", "en"),  # strict
        ("The MLP has two layers.", "en"),  # no bracket
        ("A text-to-text transformer (T5A) is used.", "en"),  # a digit
        ("It is stored as plain text (XML) here.", "en"),  # "x" inside a word, no capital
        ("The scores (AUC) are high.", "en"),  # no word gives the first letter
        ("Wir nutzen TLS (Transport-Layer-Security).", "de"),  # strict
        ("Das Gesetz gegen den unlauteren Wettbewerb (UWG) gilt.", "de"),  # out of order
        ("Das Ergebnis (n) ist gut.", "de"),  # one letter
        ("Die Studie zeigt (siehe Tabelle) mehr.", "de"),  # one capital
        # letters in another order than the long form's: no rule takes them (#1974)
        ("It needs strong convexity of the LL objective (LLSC) here.", "en"),
        # a hyphenated short form whose letters do not fit (#1974)
        ("We propose LeGo-BiO (a new method for training), here.", "en"),
        ("We propose the Lower Method (LeGo-BiO), here.", "en"),
    ],
)
def test_no_doubt_where_the_rule_is_sure(printed: str, language: str) -> None:
    assert doubts(printed, language) == ()


def test_a_hyphenated_short_form_is_one_short_form() -> None:
    """#1974: where its first letter group alone would fit too, the bracket's whole short form
    is the one asked about."""
    (doubt,) = doubts("We mine Large Gold (LG-OD) here.")
    assert doubt.question == 'Does "(LG-OD)" define the short form "LG-OD"?'
    assert doubt.options[1].label == 'a definition, read as "Large Gold, abbreviated as LG-OD,"'


def test_a_short_form_the_paper_defines_strictly_raises_no_loose_doubt() -> None:
    """A loose bracket of a short form the paper defines strictly holds a use said in full;
    a bridge there would change it, so the rule decides alone."""
    text = (
        "We train a Multi-Layer Perceptron (MLP). Each MultiLayer Perceptron (MLP) has two layers."
    )
    assert doubts(text) == ()


def test_uses_are_never_said_in_full_from_a_loose_definition() -> None:
    text = "We use the Natural Language Toolkit (NLTK). The NLTK is free, NLTK's too."
    (doubt,) = doubts(text)
    once, twice = runs(text, "en", ((doubt.id, "b"),))
    said = "We use the Natural Language Toolkit, abbreviated as NLTK. The NLTK is free, NLTK's too."
    assert (once, twice) == (said, said)


def test_a_loose_definition_in_inline_code_raises_no_doubt() -> None:
    text = "Use `eXtensible Markup Language (XML)` here."
    paper = make_document([(BlockKind.PARAGRAPH, text)], tags={0: [(4, 37, ("code",))]})
    assert STEP.examine(paper, StepContext("en")).doubts == ()


# printed, language, the paragraph read with option b (#1972)
GLUED = [
    (
        "Das Telemediengesetz (TMG; § 15)5 km gilt.",
        "de",
        "Das Telemediengesetz, kurz TMG; § 15, 5 Kilometer gilt.",
    ),
    (
        "Das Telemediengesetz (TMG; 15)5 km gilt.",
        "de",
        "Das Telemediengesetz, kurz TMG; 15, 5 Kilometer gilt.",
    ),
    (  # a decimal glued on after the bracket (#2860)
        "Das Telemediengesetz (TMG; § 15).5 km gilt.",
        "de",
        "Das Telemediengesetz, kurz TMG; § 15, 0 Komma 5 Kilometer gilt.",
    ),
    (
        "Das Telemediengesetz (TMG)5 km gilt.",
        "de",
        "Das Telemediengesetz, kurz TMG, 5 Kilometer gilt.",
    ),
    ("Das Telemediengesetz (TMG)und mehr.", "de", "Das Telemediengesetz, kurz TMG, und mehr."),
    (
        "We use the Natural Language Toolkit (NLTK)5 times.",
        "en",
        "We use the Natural Language Toolkit, abbreviated as NLTK, 5 times.",
    ),
    (
        "We use the Natural Language Toolkit (NLTK)and more.",
        "en",
        "We use the Natural Language Toolkit, abbreviated as NLTK, and more.",
    ),
    (
        "XML (eXtensible Markup Language)5 times.",
        "en",
        "XML, short for eXtensible Markup Language, 5 times.",
    ),
    (
        "We train a Support Vector Machine (SVM classifier)5 times.",
        "en",
        "We train a Support Vector Machine, abbreviated as SVM classifier, 5 times.",
    ),
]  # fmt: skip


@pytest.mark.parametrize(("printed", "language", "said"), GLUED)
def test_a_word_or_number_glued_to_a_chosen_definition_stays_apart_on_both_runs(
    printed: str, language: str, said: str
) -> None:
    """#1972: the comma said for the closing bracket is followed by a space where a letter or
    digit follows the bracket directly, so "15)5" is never read "15,5"."""
    (doubt,) = doubts(printed, language)
    assert runs(printed, language, ((doubt.id, "b"),)) == (said, said)


@pytest.mark.parametrize(
    ("printed", "language", "said"),
    [
        ("Das Telemediengesetz (TMG)¹ gilt.", "de", "Das Telemediengesetz, kurz TMG,¹ gilt."),
        (
            "We use the Natural Language Toolkit (NLTK)ᵃ here.",
            "en",
            "We use the Natural Language Toolkit, abbreviated as NLTK,ᵃ here.",
        ),
        (
            "Das Telemediengesetz (TMG) 5 km gilt.",
            "de",
            "Das Telemediengesetz, kurz TMG, 5 Kilometer gilt.",
        ),
    ],
)
def test_a_raised_mark_or_a_space_after_a_chosen_definition_reads_as_before(
    printed: str, language: str, said: str
) -> None:
    """#1972: a raised mark stays glued to the definition it marks."""
    (doubt,) = doubts(printed, language)
    assert runs(printed, language, ((doubt.id, "b"),)) == (said, said)


def test_the_doubts_keep_the_text_step_contract() -> None:
    papers = [document(printed, language) for printed, language, _, _ in CHOSEN]
    check_text_step(STEP, papers, allow_ask=False)


_PIECES = {
    "en": [
        "eXtensible Markup Language (XML)", "XML (eXtensible Markup Language)", "XML",
        "the Natural Language Toolkit (NLTK)", "NLTK", "NLTKs", "an NLTK", "NLTK's",
        "a Convolutional Network (ConvNets)", "Support Vector Machine (SVM classifier)",
        "verb-phrase ellipsis (VP ellipsis; Hardt, 2023)", "a Multi-Layer Perceptron (MLP)",
        "MultiLayer Perceptron (MLP)", "MLP", "BERT", "(Smith, 2019)", "is", "The", "and",
        "LeGo-BiO (Lower-level Agnostic Bilevel Optimization)", "LeGo-BiO",
        "Lower-level Agnostic Bilevel Optimization (LeGo-BiO)",
        ".", ",", "(", ")", "e.g.", "5 km",
    ],
    "de": [
        "Strafgesetzbuch (StGB)", "StGB (Strafgesetzbuch)", "StGB", "des StGB",
        "Datenschutz-Grundverord-\nnung (DSGVO)", "DSGVO", "Telemediengesetz (TMG; § 15)",
        "Bürgerlichen Gesetzbuches (BGB)", "die Transport-Layer-Security (TLS)", "TLS",
        "TLS-Protokoll", "Transport Layer Security (TLS-Protokoll)", "(Müller, 2019)", "ist",
        "Die", "und", ".", ",", "(", ")", "z. B.", "5 km",
    ],
}  # fmt: skip
_GAPS = st.sampled_from([" ", " ", "", "\n"])


@st.composite
def _papers(draw: st.DrawFn) -> tuple[str, list[str]]:
    """A language and a few paragraphs of loose and strict definitions and uses."""
    language = draw(st.sampled_from(["en", "de"]))
    pieces = st.tuples(st.sampled_from(_PIECES[language]), _GAPS)
    blocks = draw(st.lists(st.lists(pieces, max_size=8), min_size=1, max_size=3))
    return language, ["".join(piece + gap for piece, gap in block) for block in blocks]


@given(_papers(), st.sampled_from(["a", "b"]))
@example(("de", ["Telemediengesetz (TMG; § 15)5 km"]), "b")  # #1972
def test_both_runs_read_the_same_whatever_is_chosen(
    paper: tuple[str, list[str]], option: str
) -> None:
    """D-577: with every loose definition chosen the same way, a second run over the first
    run's script, which knows no answer, reads it the same."""
    language, texts = paper
    made = make_document([(BlockKind.PARAGRAPH, text) for text in texts], language)
    found = run_steps(made, StepContext(language), strict=True).doubts
    choices = tuple(sorted((each.doubt.id, option) for each in found if each.doubt.kind == KIND))
    first = run_steps(made, StepContext(language, choices=choices), strict=True)
    second = run_steps(
        rebuilt_from_script(made, first.script()), StepContext(language), strict=True
    )
    assert spoken_text(second.script()) == spoken_text(first.script())
