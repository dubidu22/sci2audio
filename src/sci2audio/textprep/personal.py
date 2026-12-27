"""An abbreviation supplied by the listener (#347)."""

from dataclasses import dataclass


class UnstableMeaning(ValueError):
    """The inline rules would read this meaning differently on the next pass."""


@dataclass(frozen=True)
class Abbreviation:
    language: str
    short: str
    meaning: str
    say: str = "voice"

    def __post_init__(self) -> None:
        if self.language not in ("en", "de"):
            raise ValueError("language must be en or de")
        short = self.short
        if not isinstance(short, str) or not (
            all(part.isalpha() for part in short.replace("\u2010", "-").split("-"))
            and 2 <= sum(map(str.isalpha, short)) <= 10
            and sum(map(str.isupper, short)) >= 2
        ):
            raise ValueError("short must have 2 to 10 letters including two capitals")
        if (
            not isinstance(self.meaning, str)
            or not self.meaning.strip()
            or not self.meaning.isprintable()
        ):
            raise ValueError("meaning must be nonempty text on one line")
        if self.say not in ("voice", "letters", "word"):
            raise ValueError("say must be voice, letters or word")
