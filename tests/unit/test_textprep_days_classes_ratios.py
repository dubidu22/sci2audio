"""#3074: the day "9/11", smoothness classes "C\u00b9", ratios of three and more, and short forms
beside them, each with what must stay as it was."""

from __future__ import annotations

import pytest
from linear_time import assert_linear

from sci2audio.core import BlockKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.raised_powers import closed_powers, function_classes
from sci2audio.textprep.slash_pairs import nine_eleven_de


def _both_runs(text: str, language: str) -> tuple[str, str]:
    document, context = (
        make_document([(BlockKind.PARAGRAPH, text)], language),
        StepContext(language),
    )
    first = run_steps(document, context, strict=True).script()
    second = run_steps(rebuilt_from_script(document, first), context, strict=True).script()
    return spoken_text(first), spoken_text(second)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("On Sept. 11, a.k.a. 9/11.", "On September 11, also known as 9 11."),
        ("the September attacks (9/11) and", "the September attacks (9 11) and"),
        ("the events of 9/11.", "the events of 9 11."),
        ("Response was seen in 9/11 (82%).", "Response was seen in 9 out of 11 (82%)."),
        ("He scored 9/11 on it.", "He scored 9 out of 11 on it."),
        ("in responders (9/11) and", "in responders (9 out of 11) and"),
        ("Let f be C\u00b9 and convex.", "Let f be C 1 and convex."),
        ("a C^2 function", "a C 2 function"),
        ("of class C^\u221e on it", "of class C infinity on it"),
        ("a C^k map", "a C k map"),
        ("f lies in C\u00b9(\u03a9)", "f lies in C 1(\u03a9)"),
        ("so C\u00b2 + D\u00b2 is small", "so C squared + D squared is small"),
        ("The bound is C\u00b2.", "The bound is C squared."),
        ("Since 9/11 of them failed, we stopped.", "Since 9 out of 11 of them failed, we stopped."),
        ("The curve is C^{1,1}.", "The curve is C 1,1."),
        ("a 1:2:3 split", "a 1 to 2 to 3 split"),
        ("Walk 2 mi. E. The road ends.", "Walk 2 miles east. The road ends."),
        ("the constant C\u00b2 depends", "the constant C squared depends"),
        ("were randomised 1:1:1 to", "were randomised 1 to 1 to 1 to"),
        ("a ratio of 2:1:1.", "a ratio of 2 to 1 to 1."),
        ("mixed 40:10:1 by volume", "mixed 40 to 10 to 1 by volume"),
        ("It took 1:12:45 to run.", "It took 1 hour 12 minutes 45 seconds to run."),
        ("the address 1:2:3 here", "the address 1:2:3 here"),
        ("go approx. 0.5 mi. N on I-95", "go approximately 0.5 miles north on I-95"),
        ("He was b. 1952 in Mo., and d. 2011.", "He was born 1952 in Mo., and died 2011."),
        ("Her GPA was 3.8/4.0.", "Her GPA was 3.8 out of 4 point 0."),
        ("a 3.5/4.0 GPA", "a 3.5 out of 4 point 0 GPA"),
    ],
)
def test_an_english_form_is_read(printed: str, said: str) -> None:
    assert _both_runs(printed, "en") == (said, said)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("nach dem sog. 9/11 war", "nach dem sogenannten 9 11 war"),
        ("Seit 9/11 gilt das.", "Seit 9 11 gilt das."),
        ("die Anschl\u00e4ge (9/11) in", "die Anschl\u00e4ge (9 11) in"),
        ("bei 9/11 Patienten", "bei 9 von 11 Patienten"),
        ("Er hat 9/11 Punkten.", "Er hat 9 von 11 Punkten."),
        ("wobei g C\u00b2 ist.", "wobei g C 2 ist."),
        ("eine C\u00b9-Funktion", "eine C 1-Funktion"),
        ("f \u2208 C\u00b9(\u03a9)", "f Element von C 1(\u03a9)"),
        ("Die Schranke ist C\u00b2.", "Die Schranke ist C Quadrat."),
        ("wurden 1:1:1 randomisiert", "wurden 1 zu 1 zu 1 randomisiert"),
        ("im Verh\u00e4ltnis 3:2:1 mischen", "im Verh\u00e4ltnis 3 zu 2 zu 1 mischen"),
        ("Die Zeit 1:12:45 z\u00e4hlt.", "Die Zeit 1:12:45 z\u00e4hlt."),
        ("Bei 180\u00b0 O/U-Hitze backen.", "Bei 180 Grad Ober- und Unterhitze backen."),
        (
            "3-Zi.-Whg., 850 \u20ac kalt, NK 200 \u20ac, KT 3 MM.",
            "3-Zimmer-Wohnung, 850 Euro kalt, Nebenkosten 200 Euro, Kaution 3 Monatsmieten.",
        ),
        ("im 3. Stock li. und", "im dritten Stock links und"),
        ("Er wohnt im 2. Stock re.", "Er wohnt im zweiten Stock rechts."),
        ("Pat. (m, 45 J.) kam.", "Patient (m\u00e4nnlich, 45 Jahre) kam."),
        ("Pat. (w, 45 J.) kam.", "Patientin (weiblich, 45 Jahre) kam."),
        (
            "gilt v. 1.1. b. 31.12.2024.",
            "gilt vom ersten Januar bis einunddrei\u00dfigsten Dezember 2024.",
        ),
        ("Sie kamen a. d. Schweiz.", "Sie kamen aus der Schweiz."),
        ("Neustadt a. d. Donau", "Neustadt an der Donau"),
    ],
)
def test_a_german_form_is_read(printed: str, said: str) -> None:
    assert _both_runs(printed, "de") == (said, said)


@pytest.mark.parametrize("piece", ["(9/11) ", "seit 9/11 ", "C\u00b2 ", "C^{1,", "|x|^2", "|^"])
def test_a_long_block_is_read_in_linear_time(piece: str) -> None:
    def run(text: str) -> None:
        list(nine_eleven_de(text))
        list(function_classes(text, "de"))
        list(closed_powers(text))

    assert_linear(run, lambda n: (piece * n)[:n], 80_000)


@pytest.mark.parametrize(
    ("printed", "said", "language"),
    [
        ("0\u00b1~A (", "0 plus or minus ~A (", "en"),
        ("x \u2264 ~N(0, 1)", "x less than or equal to ~N(0, 1)", "en"),
        ("x \u00d7 \u223cN(0, 1)", "x times \u223cN(0, 1)", "en"),
        ("0\u00b0\u223cA (", "0 degrees\u223cA (", "en"),
        ("x \u2264 ~N(0, 1)", "x kleiner oder gleich ~N(0, 1)", "de"),
        ("x \u00d7 \u223cN(0, 1)", "x mal \u223cN(0, 1)", "de"),
        ("A or \u223cB is false.", "A or tilde B is false.", "en"),
        ("X ~ N(0, 1)", "X is distributed as N(0, 1)", "en"),
        ("x\u00b2 ~ N(0, 1)", "x squared is distributed as N(0, 1)", "en"),
    ],
)
def test_no_sign_said_in_words_is_a_variable_before_the_tilde(
    printed: str, said: str, language: str
) -> None:
    assert _both_runs(printed, language) == (said, said)


@pytest.mark.parametrize("language", ["en", "de"])
def test_an_effect_size_and_a_molar_amount_read_the_same_on_a_second_run(language: str) -> None:
    for printed in (
        "\u03b7\u00b2\u03b7\u00b2",
        "At 10\u207b\u2070 M stars.",
        "At 10\u207b\u00b3 M stars.",
    ):
        first, second = _both_runs(printed, language)
        assert first == second
