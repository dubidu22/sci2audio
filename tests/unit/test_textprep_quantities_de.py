"""German quantities shortened with a full stop, threads and half-lives (#3067)."""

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


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("de", "Er trank 3 Fl. Wein.", "Er trank 3 Flaschen Wein."),
        ("de", "Man nehme 1 Ds. Mais.", "Man nehme 1 Dose Mais."),
        ("de", "Nach 6 Mt. Haft", "Nach 6 Monaten Haft"),
        ("de", "\u00bd Pfd. Butter", "ein halbes Pfund Butter"),
        ("de", "Sie holten 12 Pkt. Dann kam er.", "Sie holten 12 Punkte. Dann kam er."),
        ("de", "Er wiegt 80 Kg. Peter kam.", "Er wiegt 80 Kilogramm. Peter kam."),
        ("de", "Er bekam 5 J. Haft.", "Er bekam 5 Jahre Haft."),
        ("de", "Er schuldet 9 Fr. Der Rest", "Er schuldet 9 Franken. Der Rest"),
        ("de", "Es kostet Fr. 20.\u2013 am Tag.", "Es kostet 20 Franken am Tag."),
        ("de", "Es kostet Fr. 3.05 am Tag.", "Es kostet 3 Franken 5 am Tag."),
        ("de", "eine Halbwertszeit von 30,2 a", "eine Halbwertszeit von 30 Komma 2 Jahren"),
        ("de", "Schraube M8 x 1,25", "Schraube M8 mal 1 Komma 2 5"),
        ("en", "a half-life of 30.2 y", "a half-life of 30.2 years"),
        ("en", "an M10\u00d71.5 bolt", "an M10 by 1.5 bolt"),
        ("en", "at 20\u00b0 C and 68\u00b0 F", "at 20 degrees Celsius and 68 degrees Fahrenheit"),
        ("en", "a 90\u00b0 C\u2013H angle", "a 90 degree C\u2013H angle"),
    ],
)
def test_a_shortened_quantity_is_said(language: str, printed: str, said: str) -> None:
    assert first_and_second_run(printed, language) == (said, said)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("Um 12 Fr. Meier anrufen.", "Um 12 Frau Meier anrufen."),
        ("Do. 9.00, Fr. 9.30 im Haus", "Donnerstag 9.00, Freitag 9.30 im Haus"),
        ("Der Puls hatte 5 J Energie.", "Der Puls hatte 5 Joule Energie."),
    ],
)
def test_a_name_a_weekday_and_a_joule_stay(printed: str, said: str) -> None:
    assert first_and_second_run(printed, "de")[0] == said
