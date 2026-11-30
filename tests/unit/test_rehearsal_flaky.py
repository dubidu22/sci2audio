"""Rehearsal of the integration flow (#1439): a test that fails on its first try and passes
on its second, as a flake does. Removed with the cutover."""

TRIES: list[int] = []


def test_the_rehearsal_has_a_flake() -> None:
    TRIES.append(1)
    assert len(TRIES) > 1, "first try: fails on purpose"
