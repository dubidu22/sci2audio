"""German dates without their year, and colon pairs that are hours and minutes (#3043)."""

import pytest

from sci2audio.textprep.measures import running_times
from sci2audio.textprep.numbers_de import _dates


def _said(text: str) -> str:
    for date in sorted(_dates(text), key=lambda one: one.start, reverse=True):
        text = text[: date.start] + date.replacement + text[date.end :]
    return text


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("ab 1.3. frei", "ab erstem M\u00e4rz frei"),
        ("bis 30.4., jeweils", "bis drei\u00dfigsten April, jeweils"),
        ("am 12.1., 18 Uhr", "am zw\u00f6lften Januar, 18 Uhr"),
        ("am 1.3. und 5.4. sowie", "am ersten M\u00e4rz und f\u00fcnften April sowie"),
        ("zwischen 1.6. und 5.7. nicht", "zwischen erstem Juni und f\u00fcnftem Juli nicht"),
        ("Dienstag, 12.1., um", "Dienstag, zw\u00f6lfter Januar, um"),
        ("am Dienstag, 12.1., um", "am Dienstag, zw\u00f6lften Januar, um"),
        (
            "am Montag, 12.1., und Dienstag, 13.1., frei",
            "am Montag, zw\u00f6lften Januar, und Dienstag, dreizehnten Januar, frei",
        ),
    ],
)
def test_a_date_without_its_year_is_read_inside_a_sentence(printed: str, said: str) -> None:
    assert _said(printed) == said


@pytest.mark.parametrize(
    "printed",
    [
        "l\u00e4uft ab 3.9.",
        "nennt 1.2. bis 1.4. und mehr",
        "die Kapitel bis 2.3. und mehr",
        "ab 31.2. frei",
        "ebenso 2.3., wie gesagt",
    ],
)
def test_a_section_a_version_and_no_day_stay(printed: str) -> None:
    assert _said(printed) == printed


@pytest.mark.parametrize(
    ("language", "printed", "said"),
    [
        ("de", "Fahrzeit 2:43 h", ["2 Stunden 43 Minuten"]),
        ("de", "nach 1:05 Std. war Schluss", ["1 Stunde 5 Minuten"]),
        ("de", "um 14:30 h", []),
        ("de", "Startzeit 14:30 h", []),
        ("de", "Arbeitszeit von 8:00 h bis 17:00 h", []),
        ("en", "it took 2:43 hours", ["2 hours 43 minutes"]),
        ("en", "within 0:45 h", ["45 minutes"]),
        ("en", "at 14:30 hours", []),
        ("en", "arrival time 14:30 hours", []),
    ],
)
def test_hours_and_minutes_are_a_span_of_time(language: str, printed: str, said: list[str]) -> None:
    assert [read.replacement for read in running_times(printed, language)] == said
