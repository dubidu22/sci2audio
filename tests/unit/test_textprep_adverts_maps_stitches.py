"""#3079 and #3080: short forms of adverts, weather maps, courts and knitting, and brackets that
date something, each with the neighbour that must stay as printed."""

from __future__ import annotations

import pytest
from linear_time import assert_linear

from sci2audio.core import BlockKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.daily_life import amounts_of_a_day
from sci2audio.textprep.short_forms import short_forms
from sci2audio.textprep.stitches import stitches


def _both_runs(text: str, language: str) -> tuple[str, str]:
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    context = StepContext(language)
    first = run_steps(document, context, strict=True).script()
    second = run_steps(rebuilt_from_script(document, first), context, strict=True).script()
    return spoken_text(first), spoken_text(second)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("Low of 965 mb, high of 1032 mb.", "Low of 965 millibars, high of 1,032 millibars."),
        ("A 700 mb trough passed.", "A 700 millibar trough passed."),
        ("We need 512 mb of memory.", "We need 512 mb of memory."),
        ("The storm log is 800 mb.", "The storm log is 800 mb."),
        ("Heard in the 2d Cir. He won.", "Heard in the 2nd Circuit. He won."),
        ("On 3d Ave. he lived.", "On 3rd Avenue he lived."),
        ("Drive 5k mi. to it.", "Drive 5 thousand miles to it."),
        ("Sl 1, k1, psso, p2tog.", "Slip 1, knit 1, pass slipped stitch over, purl 2 together."),
        ("Levels of p53 and k2 were high, yo.", "Levels of p53 and k2 were high, yo."),
        ("The bridge (Rebuilt 2005) holds.", "The bridge (Rebuilt 2005) holds."),
        ("The study (Born 2010) shows it.", "The study shows it."),
    ],
)
def test_english(printed: str, said: str) -> None:
    assert _both_runs(printed, "en") == (said, said)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("Der 5-J.-Plan und 10 J. Garantie.", "Der 5-Jahres-Plan und 10 Jahre Garantie."),
        ("Der Zug leistet 120 tkm.", "Der Zug leistet 120 Tonnenkilometer."),
        ("450 m \u00fc. NHN liegt er.", "450 Meter \u00fcber NHN liegt er."),
        ("Er ist \u00fc. NN geplant.", "Er ist \u00fcber Normalnull geplant."),
        (
            "VB 3.500 \u20ac, K\u00fc. u. Bad neu.",
            "Verhandlungsbasis 3500 Euro, K\u00fcche und Bad neu.",
        ),
        ("Der VfB und der VB spielen.", "Der VfB und der VB spielen."),
        ("Mi ab 18 Uhr Training.", "Mittwoch ab 18 Uhr Training."),
        ("So bis 12 Uhr war es ruhig.", "So bis 12 Uhr war es ruhig."),
        ("Das U steht f\u00fcr 2 U, der Rest nicht.", "Das U steht f\u00fcr 2 U, der Rest nicht."),
        ("3 M re, 2 U, 3 M li.", "3 Maschen rechts, 2 Umschl\u00e4ge, 3 Maschen links."),
        ("Der HM. 1:20 liegt vor.", "Der HM. 1 zu 20 liegt vor."),
        ("Er (Abitur 1987) kam zur\u00fcck.", "Er (Abitur 1987) kam zur\u00fcck."),
        ("Die Studie (Wahl 2010) zeigt es.", "Die Studie zeigt es."),
    ],
)
def test_german(printed: str, said: str) -> None:
    assert _both_runs(printed, "de") == (said, said)


@pytest.mark.parametrize(
    "piece", ["965 mb ", "low 9", "k2tog, ", "2d Cir. ", "5-J.-", "1 U, 2 M re, "]
)
def test_a_long_block_is_read_in_linear_time(piece: str) -> None:
    def run(text: str) -> None:
        for language in ("en", "de"):
            list(amounts_of_a_day(text, language))
            list(stitches(text, language))
            list(short_forms(text, language))

    assert_linear(run, lambda n: (piece * n)[:n], 40_000)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        (",[1][1]\u2217,", ",\u2217,"),
        ("We saw this,[3]\u2217, too.", "We saw this,\u2217, too."),
        ("(G, \u2217, e) is a group.", "(G, star, e) is a group."),
        ("0^\u00c2 is it", "0^A-hat is it"),
        ("2^x is it", "2 to the power of x is it"),
    ],
)
def test_a_star_left_by_a_citation_and_a_marked_exponent_read_the_same_twice(
    printed: str, said: str
) -> None:
    assert _both_runs(printed, "en") == (said, said)


def test_many_finds_in_one_block_take_linear_time() -> None:
    """The later German rules were compared with every find before them, one by one (#3084)."""
    assert_linear(
        lambda text: list(short_forms(text, "de")), lambda n: ("1 U, 2 M re, " * n)[:n], 40_000
    )
