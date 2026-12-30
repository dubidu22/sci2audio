"""Roman numerals after the nouns they number (#3068)."""

from __future__ import annotations

import pytest

from sci2audio.core import BlockKind
from sci2audio.testing import make_document
from sci2audio.textprep import StepContext, run_steps, spoken_text


def first_and_second_run(text: str, language: str) -> tuple[str, str]:
    runs = [text]
    for _ in range(2):
        document = make_document([(BlockKind.PARAGRAPH, runs[-1])], language)
        run = run_steps(document, StepContext(language), strict=True)
        runs.append(spoken_text(run.script()))
    return runs[1], runs[2]


READ = [
    ("en", "The factor VIII level fell.", "The factor 8 level fell."),
    ("en", "Cranial nerves III, IV and VI", "Cranial nerves 3, 4 and 6"),
    ("en", "Complexes I, III and IV", "Complexes 1, 3 and 4"),
    ("en", "Articles I to V apply.", "Articles 1 to 5 apply."),
    ("en", "Photosystem I and photosystem II", "Photosystem 1 and photosystem 2"),
    ("en", "The type I error is small.", "The type 1 error is small."),
    ("en", "In a phase I trial", "In a phase 1 trial"),
    ("en", "class IIa and IIb drugs", "class 2a and 2b drugs"),
    ("en", "stages IB\u2013IIIA", "stages 1B to 3A"),
    ("en", "factor Xa and factor V Leiden", "factor 10a and factor 5 Leiden"),
    ("en", "Super Bowl XLVIII and Super Bowl L", "Super Bowl 48 and Super Bowl 50"),
    ("en", "Mercury (II) oxide and Mn(VII)", "Mercury (2) oxide and Mn(7)"),
    ("de", "Im Akt II singt er.", "Im Akt 2 singt er."),
    ("de", "Artikel V. Das Recht", "Artikel 5. Das Recht"),
    ("de", "Klasse IIa und IIb", "Klasse 2a und 2b"),
    (
        "de",
        "Hartz-IV-Empf\u00e4nger und Hartz I bis IV",
        "Hartz-4-Empf\u00e4nger und Hartz 1 bis 4",
    ),
    ("de", "Phase-II-Studien laufen.", "Phase-2-Studien laufen."),
    ("de", "Eisen(III)-chlorid", "Eisen(3)-chlorid"),
    ("de", "Am Ende des III. Aktes", "Am Ende des dritten Aktes"),
    ("de", "Der I. und II. Akt", "Der erste und zweite Akt"),
    ("de", "Verbrennungen II.\u2013III. Grades", "Verbrennungen zweiten bis dritten Grades"),
]


@pytest.mark.parametrize(("language", "printed", "said"), READ)
def test_a_numeral_after_its_noun_is_a_number(language: str, printed: str, said: str) -> None:
    assert first_and_second_run(printed, language) == (said, said)


@pytest.mark.parametrize(
    ("language", "printed"),
    [
        ("en", "The Act I cited is old."),  # the pronoun
        ("en", "Every season I return home."),
        ("en", "The model I used is simple."),
        ("en", "The type I like is rare."),
        ("en", "Factor V and group X stay."),  # a variable may stand there
        ("en", "The case XXX is redacted."),
        ("en", "Give the unit IV antibiotics."),  # into a vein
        ("en", "The type ID of the user"),
        ("en", "Factor IIX is a misprint."),
        ("en", "Canvas II is a shop."),  # no noun of the list
        ("de", "Die Gruppe X lernte mehr."),
        ("de", "Die Phase-IIX-Studie lief."),
        ("de", "Karl V. Reich war gro\u00df."),
    ],
)
def test_another_letter_is_no_number(language: str, printed: str) -> None:
    assert first_and_second_run(printed, language) == (printed, printed)
