"""Patents, catalogues, field notes, courses, roads and housing adverts (#3053), beside the
regression cases."""

import time
from collections.abc import Callable

import pytest

from sci2audio.core import BlockKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.adverts import lets_a_home, road_directions
from sci2audio.textprep.short_forms import short_forms


def runs(text: str, language: str) -> tuple[str, str]:
    """The text's first and second reading."""
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    context = StepContext(language)
    first = run_steps(document, context, strict=True).script()
    second = run_steps(rebuilt_from_script(document, first), context, strict=True).script()
    return spoken_text(first), spoken_text(second)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("U.S. Pat. Nos. 5,123,456 and", "U.S. Patent numbers 5,123,456 and"),
        ("an Mw 7.1 event", "a magnitude 7.1 event"),
        ("an M4.5 screw", "an M4.5 screw"),
        ("the 100m runners", "the 100m runners"),
        ("S5\u00b0W", "south 5 degrees west"),
        ("40\u00b0N 45\u00b0E", "40 degrees north 45 degrees east"),
        ("Highway 5 S of", "Highway 5 south of"),
        ("Exit 12 N, then", "Exit 12 north, then"),
        ("the 1st Inf. Div.", "the 1st Infantry Division."),
        ("5 kt of TNT", "5 kt of TNT"),
        ("pages 9-9:50", "pages 9-9:50"),
        ("5-6:30 pm", "5 to 6:30 pm"),
        ("10:30-12 a.m.", "10:30 to 12 a.m."),
        ("(1 cr.; fall)", "(1 credit; fall)"),
        ("the 5/6 GHz bands", "the 5 and 6 gigahertz bands"),
        ("2BR/1.5BA", "2 bedrooms, 1.5 bathrooms"),
        ("5 mg qd prn", "5 milligrams once daily as needed"),
    ],
)
def test_an_english_form_is_read(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


@pytest.mark.parametrize(
    ("printed", "spoken"),
    [
        ("u. l. sign. und dat. 1885", "unten links signiert und datiert 18 hundert 85"),
        ("u. r. sign.", "unten rechts signiert."),
        ("Vgl. Anm. bis S. 5", "Vergleiche Anmerkung bis Seite 5"),
        ("Anm. erforderlich", "Anmeldung erforderlich"),
        ("Abgabe bis 31.2.", "Abgabe bis 31.2."),
        ("ge\u00f6ffnet nur bis 5.6.!", "ge\u00f6ffnet nur bis f\u00fcnften Juni!"),
        ("Die 3. Div. griff an.", "Die dritte Division griff an."),
        ("in der IV. Kompanie", "in der vierten Kompanie"),
        ("nach 28 Tg.", "nach 28 Tg."),
        (
            "Wohnung, KM 600 \u20ac, NK 150 \u20ac",
            "Wohnung, Kaltmiete 600 Euro, Nebenkosten 150 Euro",
        ),
        ("die NK-Zellen und 5 \u20ac Miete", "die NK-Zellen und 5 Euro Miete"),
        ("bei KM 5", "bei KM 5"),
        ("Er kam am 3.4. Berlin war leer.", "Er kam am dritten April Berlin war leer."),
    ],
)
def test_a_german_form_is_read(printed: str, spoken: str) -> None:
    assert runs(printed, "de") == (spoken, spoken)


@pytest.mark.parametrize(
    ("rule", "piece"),
    [
        (road_directions, "Route 9 "),
        (lets_a_home, "Zimmer"),
        (lets_a_home, "Miete "),
        (lambda text: list(short_forms(text, "en")), "d. 4 Jul 1891 "),
        (lambda text: list(short_forms(text, "en")), "5 mg po "),
        (lambda text: list(short_forms(text, "de")), "wanderte n. "),
        (lambda text: list(short_forms(text, "de")), "A 3 Ri. "),
    ],
)
def test_the_rules_take_time_in_step_with_the_length(
    rule: Callable[[str], object], piece: str
) -> None:
    def seconds(length: int) -> float:
        text = piece * (length // len(piece))
        best = float("inf")
        for _ in range(3):
            start = time.perf_counter()
            found = rule(text)
            if not isinstance(found, bool | list):
                list(found)  # type: ignore[call-overload]
            best = min(best, time.perf_counter() - start)
        return best

    assert seconds(40_000) < 0.02 + 8 * seconds(10_000)
