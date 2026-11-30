"""Rehearsal of the integration flow (#1439): a test that fails, as a bug that slipped past
the gate does. Removed by the rehearsal's fix."""


def test_the_rehearsal_has_a_failure() -> None:
    assert 1 + 1 == 3, "fails on purpose"
