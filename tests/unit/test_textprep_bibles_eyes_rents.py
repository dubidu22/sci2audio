"""#3081: a letter of Paul's, an eye test, timber, a loan's term, an age limit and a rent advert,
each with the neighbour that must stay as it is."""

from __future__ import annotations

import pytest
from linear_time import assert_linear

from sci2audio.core import BlockKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.daily_life import amounts_of_a_day
from sci2audio.textprep.short_forms import short_forms


def _both_runs(text: str, language: str) -> tuple[str, str]:
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    context = StepContext(language)
    first = run_steps(document, context, strict=True).script()
    second = run_steps(rebuilt_from_script(document, first), context, strict=True).script()
    return spoken_text(first), spoken_text(second)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("See 2 Cor. 5 for this.", "See 2 Corinthians 5 for this."),
        ("Rom. 8 and 1 Cor. 13 are read.", "Romans 8 and 1 Corinthians 13 are read."),
        ("By Theorem 1 Cor. 2 holds.", "By Theorem 1 Corollary 2 holds."),
        ("See 1 Cor. 17 for this.", "See 1 Corollary 17 for this."),
        ("Record at 1080p@120Hz.", "Record at 1080p at 120 hertz."),
        ("We paid 4K at 60 sites.", "We paid 4 thousand at 60 sites."),
        ("VA was 20/40 OD and 20/25 OS.", "VA was 20 40 OD and 20 25 OS."),
        ("The vision of 20/40 patients improved.", "The vision of 20 out of 40 patients improved."),
        ("A 2x4 grid of plots.", "A 2 times 4 grid of plots."),
        ("Use 2x4 wooden posts.", "Use 2 by 4 wooden posts."),
        ("Studs stand 16 in. o.c. in a wall.", "Studs stand 16 inches on centre in a wall."),
        ("The office is at 12 E. 42d St.", "The office is at 12 East 42nd Street."),
        ("He was born in 1450, d. 1516.", "He was born in 1450, died 1516."),
    ],
)
def test_english(printed: str, said: str) -> None:
    assert _both_runs(printed, "en") == (said, said)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("Eine Laufzeit von 10 J. ist lang.", "Eine Laufzeit von 10 Jahren ist lang."),
        ("Lfz.: 5 J., Zins 3 %.", "Laufzeit: 5 Jahre, Zins 3 Prozent."),
        ("Die Arbeit von 10 J wirkt.", "Die Arbeit von 10 Joule wirkt."),
        ("Jugendliche u. 18 J. zahlen.", "Jugendliche unter 18 Jahren zahlen."),
        ("Kinder u. 6 Betreuer fahren.", "Kinder und 6 Betreuer fahren."),
        ("Haus, erb. 1890, erw. 1920.", "Haus, erbaut 18 hundert 90, erweitert 19 hundert 20."),
        ("Erstm. erw. 1480.", "Erstm. erw\u00e4hnt 14 hundert 80."),
        ("Matth. 5,3 sagt es.", "Matth\u00e4us 5, 3 sagt es."),
        ("Nach 2 Std. 3/4 der Strecke.", "Nach 2 Stunden 3 Viertel der Strecke."),
        ("Die tgl. Dosis ist klein.", "Die t\u00e4gliche Dosis ist klein."),
        ("Zimmer inkl. Fr\u00fchst. und Bad.", "Zimmer inklusive Fr\u00fchst\u00fcck und Bad."),
        ("Der BJ ist neu.", "Der BJ ist neu."),
    ],
)
def test_german(printed: str, said: str) -> None:
    assert _both_runs(printed, "de") == (said, said)


@pytest.mark.parametrize(
    ("piece", "language"),
    [
        ("Kinder u. ", "de"),
        ("Laufzeit von ca. ", "de"),
        ("Std. 3/", "de"),
        ("4K @ ", "en"),
        ("2 x ", "en"),
    ],
)
def test_the_amounts_take_linear_time(piece: str, language: str) -> None:
    def run(text: str) -> None:
        list(amounts_of_a_day(text, language))
        list(short_forms(text, language))

    assert_linear(run, lambda n: (piece * n)[:n], 40_000)
