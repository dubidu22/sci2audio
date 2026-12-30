"""Units named without a number (#3116)."""

from __future__ import annotations

import pytest
from linear_time import assert_linear

from sci2audio.textprep.units import find_readings
from sci2audio.textprep.units_alone import units_alone


def _read(text: str, language: str = "en") -> str:
    said, at = "", 0
    for reading in sorted(find_readings(text, language), key=lambda found: found.start):
        said += text[at : reading.start] + reading.words
        at = reading.end
    return said + text[at:]


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("The density in kg/m\u00b3 is", "The density in kilograms per cubic metre is"),
        ("We report BMI (kg/m\u00b2).", "We report BMI (kilograms per square metre)."),
        ("Given in m/s.", "Given in metres per second."),
        ("Pressure in kPa rose.", "Pressure in kilopascals rose."),
        ("Pressure in mm Hg rose.", "Pressure in millimetres of mercury rose."),
        ("Lengths in mm and cm.", "Lengths in millimetres and centimetres."),
        ("Time (s) and mass (g).", "Time (seconds) and mass (grams)."),
        ("The mg/kg dose fell.", "The milligram per kilogram dose fell."),
        ("We use mg kg\u207b\u00b9 here.", "We use milligrams per kilogram here."),
    ],
)
def test_a_unit_named_alone_is_read(printed: str, spoken: str) -> None:
    assert _read(printed) == spoken


@pytest.mark.parametrize(
    "text",
    [
        "It ran at kilometres per hour (km/h) then.",
        "The speed in km/h (kilometres per hour) is",
        "We used MS/MS here.",
        "At 5 (am/pm) we met.",
        "The V/mL axis is",
        "It is N/A (N/A) here.",
        "Britain (GB) and Canada (MB)",
        "The date is mm/dd/yyyy.",
        "We measured mass (m) here.",
        "The ratio g/L rose.",
    ],
)
def test_what_may_be_something_else_stays(text: str) -> None:
    assert _read(text) == text


@pytest.mark.parametrize(
    "piece", ["in mm and cm, ", "(kg/m\u00b2 ", "mg/kg/", "mg kg\u207b\u00b9 ", "in "]
)
def test_a_long_text_costs_linear_time(piece: str) -> None:
    assert_linear(lambda text: list(units_alone(text)), lambda n: piece * n, 4_000)
