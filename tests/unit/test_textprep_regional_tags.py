"""No step fails on a language tag that names a region ("en-US", "de-AT"), as most EPUBs carry one.

A step that looks a rule up by the whole tag ends in a KeyError, and its document is then read
without that step."""

from pathlib import Path

import pytest

from sci2audio.core import BlockKind
from sci2audio.testing import make_document
from sci2audio.testing.regression import load_cases
from sci2audio.textprep import StepContext, run_steps

_REGRESSION = Path(__file__).resolve().parents[1] / "regression"
_PARTS = 4


@pytest.mark.parametrize("part", range(_PARTS))
@pytest.mark.parametrize(
    ("cases", "tag"),
    [("english.toml", "en-US"), ("english.toml", "en-GB"), ("german.toml", "de-AT")],
)
def test_no_step_fails_on_a_regional_tag(cases: str, tag: str, part: int) -> None:
    texts = [
        block.text
        for case in load_cases(_REGRESSION / cases)[part::_PARTS]
        for block in case.document.blocks
        if block.text.strip()
    ]
    assert texts
    document = make_document([(BlockKind.PARAGRAPH, text) for text in texts], tag)
    problems = run_steps(document, StepContext(tag)).problems
    assert not problems
