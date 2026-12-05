"""The Hypothesis profiles of tests/conftest.py (#1291)."""

import pytest
from hypothesis import settings


@pytest.mark.parametrize("profile", ["dev", "ci", "nightly"])
def test_no_profile_has_a_deadline(profile: str) -> None:
    # precheck runs under `dev` on a busy machine: a deadline there turns load into a
    # FlakyFailure that `ci` and `nightly` never show (#1291)
    assert settings.get_profile(profile).deadline is None
