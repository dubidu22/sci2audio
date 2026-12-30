"""The text a second run reads, found without a walk where nothing can go (#3020)."""

from dataclasses import replace

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from sci2audio.textprep import characters, readings


def _walked(text: str, skipped: frozenset[int]) -> list[int]:
    """What `readings._kept` absorbs, character by character: the rule in its plain form."""
    kept: list[int] = []
    at = 0
    while at < len(text):
        if at in skipped or text[at] in characters.INVISIBLE:
            at += 1
        elif text[at] == characters.SOFT_HYPHEN:
            at += 2 if text[at + 1 : at + 2] == "\n" else 1
        else:
            kept.append(at)
            at += 1

    def before(n: int) -> str:
        while n > 0 and text[kept[n - 1]] in characters.ACCENTS:
            n -= 1
        return text[kept[n - 1]] if n else ""

    def after(n: int) -> str:
        if n >= len(kept) - 1:
            return ""
        read = text[kept[n + 1]]
        if read not in characters.ACCENTS or n + 2 >= len(kept):
            return read
        apart = any(gone in skipped for gone in range(kept[n] + 1, kept[n + 2]))
        return read if apart else read + text[kept[n + 2]]

    return [
        at for n, at in enumerate(kept) if not characters.is_stray(text, at, before(n), after(n))
    ]


_RARE = "".join(sorted(characters.INVISIBLE)[:3]) + characters.SOFT_HYPHEN + "\u00b4\u00a8\u02dc'"
_TEXTS = st.text(alphabet="aeu x1.(=\n" + _RARE, max_size=24)


@given(_TEXTS, st.sets(st.integers(0, 23)))
@example("caf\u00b4e 3:\u00ad4", set())
@example("soft\u00ad\nhyphen", {5})
@example("plain words", {2, 3})
@example("", set())
def test_what_a_second_run_reads_is_what_the_walk_finds(text: str, gone: set[int]) -> None:
    skipped = frozenset(at for at in gone if at < len(text))
    assert list(readings._kept(text, skipped, absorb=True)) == _walked(text, skipped)


@pytest.mark.parametrize("skipped", [frozenset(), frozenset({1, 2})])
def test_a_text_without_a_character_that_can_go_is_not_walked(
    monkeypatch: pytest.MonkeyPatch, skipped: frozenset[int]
) -> None:
    asked = []
    producers = readings._producers()

    def is_stray(text: str, at: int, before: str, after: str) -> bool:
        asked.append(at)
        return producers.is_stray(text, at, before, after)

    monkeypatch.setattr(readings, "_producers", lambda: replace(producers, is_stray=is_stray))
    text = "A plain sentence of a paper, as most of them are."
    kept = readings._kept(text, skipped, absorb=True)
    assert list(kept) == [at for at in range(len(text)) if at not in skipped]
    assert asked == []
