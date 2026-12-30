"""The way through a program's menus (#3110); its sentences are regression cases."""

from __future__ import annotations

import pytest
from linear_time import assert_linear

from sci2audio.textprep.menu_paths import menu_joints


def _signs(text: str) -> list[str]:
    return [text[start:end] for start, end in menu_joints(text)]


@pytest.mark.parametrize(
    ("printed", "signs"),
    [
        ("Go to Settings > Privacy > Cookies.", [" > ", " > "]),
        ("Home > Products > Shoes", [" > ", " > "]),
        ("Click File->Save As", ["->"]),
        ("W\u00e4hlen Sie Datei \u2192 Drucken", [" \u2192 "]),
        ("\u00d6ffnen Sie \u201eDatei\u201c > \u201eDrucken\u201c", [" > "]),
    ],
)
def test_the_signs_between_menus_are_found(printed: str, signs: list[str]) -> None:
    assert _signs(printed) == signs


@pytest.mark.parametrize(
    "printed",
    [
        "Oslo > Bergen > Troms\u00f8",
        "We choose A > B here",
        "Open the file if x > 3",
        "Select rows. Germany > France",
        "Use n > 30 in Settings",
        "File > 3 MB",
    ],
)
def test_a_comparison_is_no_menu(printed: str) -> None:
    assert _signs(printed) == []


@pytest.mark.parametrize("piece", ["Open ", "Open File ", "File > ", "File -", "Go to A", "> "])
def test_long_rows_of_menus_take_linear_time(piece: str) -> None:
    assert_linear(menu_joints, lambda size: piece * size, 4000)
