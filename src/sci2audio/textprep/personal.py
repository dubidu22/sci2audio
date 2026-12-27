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
    full: str = "default"
    source: str = "list"
    explicit_say: bool = False

    @property
    def pronunciation(self) -> str | None:
        return None if self.say == "inherit" else self.say

    def __post_init__(self) -> None:
        if type(self.explicit_say) is not bool:
            raise ValueError("invalid pronunciation flag")
        if self.language not in ("en", "de"):
            raise ValueError("language must be en or de")
        short = self.short
        if not isinstance(short, str) or not (
            all(part.isalpha() for part in short.replace("\u2010", "-").split("-"))
            and 2 <= sum(map(str.isalpha, short)) <= 10
            and sum(map(str.isupper, short)) >= 2
        ):
            raise ValueError("short must have 2 to 10 letters including two capitals")
        if self.source not in ("list", "document", "paper"):
            raise ValueError("invalid abbreviation source")
        if self.full not in ("default", "always", "never"):
            raise ValueError("full must be default, always or never")
        if self.source != "paper" and (
            not isinstance(self.meaning, str)
            or not self.meaning.strip()
            or not self.meaning.isprintable()
        ):
            raise ValueError("meaning must be nonempty text on one line")
        if self.source == "paper" and self.meaning != "":
            raise ValueError("a paper preference has no supplied meaning")
        if self.source != "list" and self.say == "inherit":
            return
        if self.say not in ("voice", "letters", "word"):
            raise ValueError("say must be voice, letters or word")
