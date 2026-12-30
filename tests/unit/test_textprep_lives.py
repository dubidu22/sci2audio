"""The signs of birth, death and marriage before a day or a year (#3064)."""

import pytest

from sci2audio.core import BlockKind
from sci2audio.testing import make_document
from sci2audio.textprep import StepContext, run_steps, spoken_text


def _said(text: str, language: str) -> str:
    document = make_document([(BlockKind.PARAGRAPH, text)], language)
    return spoken_text(run_steps(document, StepContext(language), strict=True).script())


@pytest.mark.parametrize(
    ("language", "printed", "spoken"),
    [
        (
            "de",
            "Goethe (* 28. August 1749 in Frankfurt; \u2020 22. M\u00e4rz 1832 in Weimar)",
            "Goethe (geboren am achtundzwanzigsten August 17 hundert 49 in Frankfurt; gestorben am"
            " zweiundzwanzigsten M\u00e4rz 18 hundert 32 in Weimar)",
        ),
        (
            "de",
            "Goethe (*1749, \u20201832)",
            "Goethe (geboren 17 hundert 49, gestorben 18 hundert 32)",
        ),
        ("de", "M\u00fcller (\u2020 1945) war", "M\u00fcller (gestorben 19 hundert 45) war"),
        (
            "de",
            "(* um 1400; \u2020 vor dem 26. Februar 1468)",
            "(geboren um 14 hundert; gestorben vor dem sechsundzwanzigsten Februar 14 hundert 68)",
        ),
        ("de", "\u2020 Ende 1510 war", "\u2020 Ende 15 hundert 10 war"),
        ("de", "(\u26ad 1806)", "(verheiratet seit 18 hundert 6)"),
        (
            "de",
            "geb. 12.3.1901, gest. 4. Mai 1980",
            "geboren am zw\u00f6lften M\u00e4rz 19 hundert 1, gestorben am vierten Mai"
            " 19 hundert 80",
        ),
        ("de", "(geb. am 12. M\u00e4rz 1901)", "(geboren am zw\u00f6lften M\u00e4rz 19 hundert 1)"),
        (
            "de",
            "* 2019 wurden 12 F\u00e4lle gez\u00e4hlt",
            "* 2019 wurden 12 F\u00e4lle gez\u00e4hlt",
        ),
        ("de", "\u2020 3 F\u00e4lle fehlen", "\u2020 3 F\u00e4lle fehlen"),
        (
            "en",
            "Darwin (* 12 February 1809; \u2020 19 April 1882)",
            "Darwin (born 12 February 1809; died 19 April 1882)",
        ),
        ("en", "Darwin (* 1809; \u2020 1882)", "Darwin (born 1809; died 1882)"),
        ("en", "Curie (d. July 4, 1934)", "Curie (died July 4, 1934)"),
        ("en", "* 12 May 2020 update", "* 12 May 2020 update"),
    ],
)
def test_a_life_is_told_the_same_on_a_second_run(language, printed, spoken):
    said = _said(printed, language)
    assert said == spoken
    assert _said(said, language) == spoken
