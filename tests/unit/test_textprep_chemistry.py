"""Chemical formulas letter by letter (#3072), beside the regression cases."""

import pytest
from linear_time import assert_linear

from sci2audio.core import BlockKind
from sci2audio.testing import make_document, rebuilt_from_script
from sci2audio.textprep import StepContext, run_steps, spoken_text
from sci2audio.textprep.chemistry import formula_amounts, sexes, spelled_formulas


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
        ("LiFePO4 and SrTiO3", "L.I.F.E.P.O4 and S.R.T.I.O3"),
        ("Ca(OH)2 and YBa2Cu3O7", "C.A(OH)2 and Y.B.A2C.U3O7"),
        ("an AlGaAs/GaAs layer", "an A.L.G.A.A.S/G.A.A.S layer"),
        ("NOx, SO4 and PO4", "N.O.x, S.O4 and P.O4"),
        ("the Na+ and Fe3+ ions", "the N.A+ and F.E3+ ions"),
        ("the Fe content", "the F.E content"),
        # the voices spell these as they stand
        ("H2SO4, HCl, MgCl2 and CO2", "H2SO4, HCl, MgCl2 and CO2"),
        # words, names and files
        ("HeLa cells and SARS-CoV-2", "HeLa cells and SARS-CoV-2"),
        ("the value NaN", "the value NaN"),
        ("In 3 cases No 2 was as it is", "In 3 cases No 2 was as it is"),
        ("run NaCl_2.py and NaCl.py", "run NaCl_2.py and NaCl.py"),
        ("the CoNLL and PyTorch data", "the CoNLL and PyTorch data"),
        ("NO one came", "NO one came"),
        ("two SAs and three PCs", "two SAs and three PCs"),
        ("the 95% CrI", "the 95% credible interval"),
        ("BeOS and InFO are names", "BeOS and InFO are names"),
        ("an SaO2 of 95% and FiO₂ 0.4", "an S.A.O2 of 95% and F.I.O₂ 0.4"),
        ("SpO2 fell", "SpO2 fell"),
        ("We call it LeGo-BiO here", "We call it LeGo-BiO here"),
        ("a GaAs-AlAs layer", "a G.A.A.S-A.L.A.S layer"),
        ("the TiO2-CuO layer", "the T.I.O2-C.U.O layer"),
        ("an n-GaAs wafer", "an n-G.A.A.S wafer"),
        ("KNO3 was added", "K.N.O3 was added"),
        ("the rate t1/20", "the rate t1/20"),
    ],
)
def test_a_formula_is_spelled_and_a_word_is_not(printed: str, spoken: str) -> None:
    assert runs(printed, "en") == (spoken, spoken)


def test_a_full_stop_after_a_formula_ends_its_sentence() -> None:
    printed = "Dissolve the NaCl. Then wait."
    assert runs(printed, "en")[0] == "Dissolve the N.A.C.L. Then wait."


@pytest.mark.parametrize("piece", ["NaCl", "Na", "(NaCl)2", "10^-3 ", "LeGo-BiO "])
def test_a_long_block_is_read_in_linear_time(piece: str) -> None:
    def run(text: str) -> None:
        list(spelled_formulas(text))
        list(sexes(text, "en"))
        list(formula_amounts(text, "en"))

    assert_linear(run, lambda n: (piece * n)[:n], 80_000)


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("5 \u00d7 10\u207b\u00b3M war", "5 mal 10 hoch minus 3 Molar war"),
        ("10^-3M war", "10 hoch minus 3 Molar war"),
        ("10^{-3}M war", "10 hoch minus 3 Molar war"),
        ("10^3M war", "10^3M war"),
        ("Im I. und II. Jh. war", "Im ersten und zweiten Jahrhundert war"),
        ("des II. und III. Jhs. v. Chr.", "des zweiten und dritten Jahrhunderts vor Christus."),
    ],
)
def test_a_glued_molar_sign_and_two_centuries_in_german(printed: str, said: str) -> None:
    assert runs(printed, "de") == (said, said)


@pytest.mark.parametrize("printed", ["10\u207b\u00b3M was", "10^-3M was", "10^{-3}M was"])
def test_a_glued_molar_sign_in_english(printed: str) -> None:
    said = "10 to the power of minus 3 molar was"
    assert runs(printed, "en") == (said, said)
