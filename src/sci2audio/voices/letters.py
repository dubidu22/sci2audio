"""Spelled abbreviations at the listener's pace (#295, D-554).

Both voices spell an all-capitals word they don't know ("NLP", "LSTM") as one quick word:
the English voice at 6 to 7 letters a second, faster than its ordinary syllables (4.9 a
second). The synthesis parameter `letter_speed` (1.0 = as today) slows only the sounds of
those spelled letters: Kokoro predicts a length for every sound and divides it by the speed,
so the speed is given per sound, and the rest of the sentence keeps its pace and melody.

This module finds which sounds those are; it imports neither torch nor kokoro at import
time.

- English (misaki): a token of two or more capital letters, maybe with a plural or
  possessive "s" ("GPUs", "BERT's"), whose sounds are misaki's own spelling of its letters
  (`lexicon.get_NNP`), stress marks aside. Words misaki says as words ("NASA") are left
  alone.
- German (espeak-ng): a word of two or more capital letters whose sounds, said alone, are
  those of its letters said one by one ("BERT" is said "Bert" and left alone). Its sounds
  are then found in the sentence's sounds, between word boundaries; where espeak-ng said
  them otherwise in the sentence, the word keeps the voice's pace.

A dotted form of capitals ("W.E.I.R.D", "U.S.") is slowed like the word: the acronyms step
writes one to make the voice spell a term it would say as a word (#1704), and both voices
spell it (measured). Mixed case ("RoBERTa"), single letters, small dotted letters ("i.i.d.")
and letters with digits ("GPT-4") are not slowed.

It also makes mathematical letters plain ones a voice can say (`plain_letters`, #1087) and sets
Greek letters apart from what they are glued to (`greek_apart`, #3100).
"""
# ruff: noqa: RUF002, RUF003 (the docstrings and comments name the letters made plain)

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from itertools import pairwise
from typing import Any

from sci2audio.voices.errors import InvalidInputError

LETTER_SPEED_MIN = 0.25
LETTER_SPEED_MAX = 1.0

# two or more letters, all capitals, maybe a plural or possessive "s"
_CAPITALS = re.compile(r"\A([^\W\d_]{2,}?)(s|['\u2019]s)?\Z")
# two or more letters with a full stop between them, maybe one after the last, maybe a plural
# or possessive "s" ("W.E.I.R.D", "U.S.", "W.E.I.R.D's")
_DOTTED = r"(?:[^\W\d_]\.)+[^\W\d_]\.?(?:s|['\u2019]s)?"
_DOTTED_WORD = re.compile(rf"\A{_DOTTED}\Z")
# what does not count when sounds are compared: stress, length, white space, punctuation
_MARKS = re.compile(r"[\u02c8\u02cc\u02d0\s.,;:!?\u2026\u2014\u2013\-'\"()\u201c\u201d]")
# a word boundary in espeak-ng's sounds: start, end, white space or punctuation
_EDGE_CHARS = " \t\n.,;:!?\u2026\u2014\u2013-'\"()\u201c\u201d"
_EDGE = "".join(re.escape(char) for char in _EDGE_CHARS)
# a plural or possessive ending adds at most two sounds (a "z" or "s", maybe a vowel)
_ENDING = 2


def plain_letters(text: str) -> str:
    """`text` with each mathematical letter or digit ("𝑚", "𝐀", "𝛺", "𝟏") and each
    letterlike symbol that is one plain letter ("ℎ", "ℝ") as that plain character, which
    is what a voice can say: the script keeps a slanted letter after a number as printed,
    a variable ("2 𝑚 + 1", #1087). One character for one, so no offset into the text moves.
    """
    if text.isascii():
        return text
    return "".join(_plain_letter(char) if char > "\u20ff" else char for char in text)


def _plain_letter(char: str) -> str:
    plain = unicodedata.normalize("NFKC", char)
    if len(plain) != 1:
        return char
    if "\U0001d400" <= char <= "\U0001d7ff":
        return plain
    # the letterlike symbols; "ℹ" is a sign, not a letter of a formula
    if "\u2100" <= char <= "\u214f" and char != "\u2139" and plain.isascii() and plain.isalpha():
        return plain
    return char


# part of both Kokoro voices' versions in the chunk cache key: raised when a change here makes a
# text sound different
KNOWN_LETTERS = 3

# a Latin letter with a mark Unicode does not take apart ("LATIN SMALL LETTER B WITH STROKE")
_MARKED_LATIN = re.compile(r"LATIN (?P<case>SMALL|CAPITAL) LETTER (?P<letter>[A-Z]) WITH ")
# letters with no such name: the dotless i and j, the florin sign, and the half rings of
# Arabic names ("Qur\u02bean"), an apostrophe in plain type
_KNOWN = str.maketrans(
    {"\u0131": "i", "\u0237": "j", "\u0192": "f", "\u2206": "\u0394"}
    | dict.fromkeys("\u02bb\u02bd\u02be\u02bf", "'")
)


def known_letters(text: str) -> str:
    """`plain_letters` of `text`, and each letter Kokoro's front ends spell as a code number
    ("Nguyễn" as "N G U Y letter 1 E C 5 N") as the letter they know (#2707): "Nguyen", "Husain",
    "ε" for "ϵ". Letters up to "ž" they know. One character for one, as there."""
    plain = plain_letters(text)
    if all(char < "\u0131" for char in plain):
        return plain
    return "".join(_known_letter(char) for char in plain).translate(_KNOWN)


def _known_letter(char: str) -> str:
    if "\u0370" <= char <= "\u03ff":  # the symbol forms of Greek letters
        folded = unicodedata.normalize("NFKC", char)
        return folded if len(folded) == 1 and "\u0370" <= folded <= "\u03ff" else char
    if not ("\u0180" <= char <= "\u024f" or "\u1e00" <= char <= "\u1eff"):
        return char
    base = unicodedata.normalize("NFD", char)[0]
    if base.isascii():
        return base
    marked = _MARKED_LATIN.match(unicodedata.name(char, ""))
    if marked is None:
        return char
    return marked["letter"] if marked["case"] == "CAPITAL" else marked["letter"].lower()


_NAMES = [
    "Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta", "Eta", "Theta", "Iota", "Kappa", "Lambda",
    "Mü", "Nü", "Xi", "Omikron", "Pi", "Rho", "Sigma", "Sigma", "Tau", "Ypsilon", "Phi", "Chi",
    "Psi", "Omega",
]  # fmt: skip
# espeak-ng's German voice says a Greek letter as modern Greek does: "β" as "vita", "μ" as "mi".
# From alpha to omega, the sigma at a word's end before the other
GERMAN_GREEK = {chr(0x3B1 + n): name for n, name in enumerate(_NAMES)}
_ALPHABET = "".join(GERMAN_GREEK).replace("\u03c2", "")
ENGLISH_GREEK = {"\u03c7": "chi"}  # misaki says "χ" as "chai"
_GREEK = re.compile("[\u0370-\u03ff\u1f00-\u1fff\u00b5\u2126]+")


def greek_apart(text: str, names: Mapping[str, str]) -> str:
    """`text` with a space between a Greek letter of a formula and a letter it is glued to, and
    the letters in `names` as their names. Both voices run the two together: "ΔH" was said
    "delta", "2πr" "two pier" and "Aβ" "abeta" (#3100). Greek words stay as they are."""
    runs = list(_GREEK.finditer(text))
    if not runs:
        return text
    parts: list[str] = []
    done = 0
    for run, is_word in zip(runs, _in_greek_words(text, runs), strict=True):
        before, after = text[: run.start()][-1:], text[run.end() : run.end() + 1]
        if is_word or (run[0] == "\u00b5" and after.isalpha()):  # "µF" is a unit's prefix
            continue
        letters = [unicodedata.normalize("NFKC", char) for char in run[0]]
        said = [names.get(char.lower(), char) for char in letters]
        named = said != letters  # a name needs its space beside a digit too: "2 Pi"
        parts += [text[done : run.start()], _gap(before, named), " ".join(said), _gap(after, named)]
        done = run.end()
    return "".join(parts) + text[done:]


def _gap(beside: str, named: bool) -> str:
    return " " if beside.isalpha() or (named and beside.isdecimal()) else ""


def _in_greek_words(text: str, runs: Sequence[re.Match[str]]) -> list[bool]:
    """For each run of Greek letters, whether it is a word of Greek: three letters or more that
    are no piece of the alphabet ("αβγ"), one with an accent, or a short one beside such."""
    words = [
        any(char not in GERMAN_GREEK for char in unicodedata.normalize("NFKC", run[0]).lower())
        or (len(run[0]) > 2 and run[0].lower() not in _ALPHABET)
        for run in runs
    ]
    near = [text[one.end() : two.start()] in (" ", ", ") for one, two in pairwise(runs)]
    for order in (range(len(near)), range(len(near) - 1, -1, -1)):
        for n in order:
            if near[n] and (words[n] or words[n + 1]):
                words[n] = words[n + 1] = True
    return words


def letter_speed(value: Any) -> float:
    """The `letter_speed` parameter as a number, or InvalidInputError."""
    if isinstance(value, bool):
        raise InvalidInputError(f"letter_speed must be a number, got {value!r}")
    try:
        speed = float(value)
    except (TypeError, ValueError):
        raise InvalidInputError(f"letter_speed must be a number, got {value!r}") from None
    if not math.isfinite(speed) or not LETTER_SPEED_MIN <= speed <= LETTER_SPEED_MAX:
        raise InvalidInputError(
            f"letter_speed must be between {LETTER_SPEED_MIN} and {LETTER_SPEED_MAX}, got {value}"
        )
    return speed


def capitals(word: str) -> str | None:
    """The letters of an all-capitals word ("GPUs" → "GPU") or of a dotted form of capitals
    ("W.E.I.R.D's" → "WEIRD"), else None."""
    if "." in word:
        if _DOTTED_WORD.match(word) is None:
            return None
        letters = "".join(char for char in word.rstrip("s'\u2019.") if char != ".")
        return letters if letters.isupper() else None
    match = _CAPITALS.match(word)
    if match is None or not match.group(1).isupper():
        return None
    return match.group(1)


def _plain(sounds: str) -> str:
    return _MARKS.sub("", sounds)


def is_spelled(said: str, letters: str | None) -> bool:
    """True if `said` is `letters` (the word's letters said one by one), stress and
    punctuation aside, maybe with a plural or possessive ending."""
    if not letters:
        return False
    plain, spelled = _plain(said), _plain(letters)
    return bool(spelled) and plain.startswith(spelled) and len(plain) - len(spelled) <= _ENDING


def english_spans(
    tokens: Sequence[Any], spell: Callable[[str], str | None]
) -> list[tuple[int, int]]:
    """Where in kokoro's sounds of `tokens` (`KPipeline.tokens_to_ps`) the voice spells
    letters; `spell(letters)` is misaki's spelling of a word's letters. Each token needs
    `text`, `phonemes` and `whitespace`, as misaki's tokens have them."""
    raw = ""
    found: list[tuple[int, int]] = []
    for token in tokens:
        sounds = token.phonemes or ""
        letters = capitals(token.text)
        if letters is not None and sounds and is_spelled(sounds, spell(letters)):
            found.append((len(raw), len(raw) + len(sounds)))
        raw += sounds + (" " if token.whitespace else "")
    shift = len(raw) - len(raw.lstrip())  # tokens_to_ps strips the joined sounds
    return [(start - shift, stop - shift) for start, stop in found]


def german_spans(text: str, sounds: str, phonemize: Callable[[str], str]) -> list[tuple[int, int]]:
    """Where in `sounds` (part of the sounds of `text`) the voice spells letters;
    `phonemize` gives the voice's sounds of any text."""
    forms: set[str] = set()
    for word in set(
        re.findall(rf"(?<![^\W\d_.]){_DOTTED}(?![^\W\d_])|[^\W\d_]+(?:['\u2019]s)?", text)
    ):
        letters = capitals(word)
        if letters is None:
            continue
        alone = phonemize(word).strip(_EDGE_CHARS)
        if alone and is_spelled(alone, phonemize(" ".join(letters))):
            forms.add(alone)
    found: list[tuple[int, int]] = []
    for form in sorted(forms, key=len, reverse=True):
        pattern = re.compile(rf"(?<![^{_EDGE}]){re.escape(form)}(?![^{_EDGE}])")
        for match in pattern.finditer(sounds):
            span = match.span()
            if not any(start < span[1] and span[0] < stop for start, stop in found):
                found.append(span)
    return sorted(found)


def per_sound(
    sounds: str,
    vocab: Mapping[str, int],
    spans: Iterable[tuple[int, int]],
    speed: float,
    factor: float,
) -> list[float]:
    """The speed of every sound kokoro speaks for `sounds`: the sounds it knows (as
    `KModel.forward` filters them), between its two padding tokens; `speed * factor` inside
    `spans`, `speed` elsewhere."""
    inside = [False] * len(sounds)
    for start, stop in spans:
        for index in range(max(start, 0), min(stop, len(sounds))):
            inside[index] = True
    known = [
        speed * factor if slow else speed
        for sound, slow in zip(sounds, inside, strict=True)
        if vocab.get(sound) is not None
    ]
    return [speed, *known, speed]


def speed_tensor(values: Sequence[float], device: Any) -> Any:
    """`per_sound` as the tensor kokoro's `KModel` divides its sound lengths by."""
    import torch

    return torch.tensor([list(values)], dtype=torch.float32, device=device)
