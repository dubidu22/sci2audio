"""The settings of one job, passed in for each job (no global state; CLAUDE.md): how a
job's choices are laid over the saved settings, and the record forms the settings are
written in (the settings file, the report and job record, the job board)."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Set
from dataclasses import dataclass, fields, replace
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from sci2audio.app.cost import DEFAULT_MODEL, PRICES
from sci2audio.textprep import (
    ACRONYM_FULL_USES,
    ACRONYM_SCOPES,
    DEFAULT_SWITCHED_OFF,
    WORDING,
    Category,
    default_footnote_hint,
    footnote_hint_problem,
)

MIN_SPEED = 0.5
MAX_SPEED = 2.0
# The paces of letters the voice spells out ("NLP"), as factors of the speed (#295, D-554):
# measured English letters a second at speed 1.0: 5.8 to 7.0, 4.2 to 4.8, 2.9 to 3.5.
LETTER_PACES: dict[str, float] = {"normal": 1.0, "slower": 0.7, "slowest": 0.5}
# The kinds a job may skip silently: those whose items are read as a notice (spec #2294,
# decision 17).
SILENT_KINDS = frozenset({Category.FORMULAS, Category.TABLES_AND_FIGURES, Category.CODE})
CONFIG_VERSION = 1  # of the settings file's form
# The longest text a kept setting may hold, in characters: the settings file's reader and
# the API's models take the same limits, so every value the file gives can be shown (#1619).
# PATH_MAX is 4096 on Linux and 1024 on macOS; the API never saved a longer folder.
NAME_LIMIT = 64  # a language tag, a voice, a model
FOLDER_LIMIT = 4096
_LANGUAGE = re.compile(r"\A[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*\Z")


class EveryChapter(Enum):
    """The choice of every chapter, the reference list included, made before the chapter
    count is known (#112): the job resolves it once it has read the file."""

    EVERY = "every"


EVERY_CHAPTER = EveryChapter.EVERY


def chapters_data(chapters: tuple[int, ...] | EveryChapter | None) -> list[int] | None:
    """The chapter choice as JSON keeps it. EVERY_CHAPTER has no form there: the job turns
    it into the document's indices first, so a record reads as an explicit list does (#112)."""
    if isinstance(chapters, EveryChapter):
        raise ValueError("every chapter is kept as the document's chapter indices")
    return None if chapters is None else list(chapters)


@dataclass(frozen=True)
class JobSettings:
    """What the person chose for one job.

    `chapters` are indices into the job's chapter list (`find_chapters`), in the order they
    are read (#119; a set given here, which has no order, is read in printed order); None
    means the default choice: every chapter but the reference list (Q6); EVERY_CHAPTER every
    one, which the job turns into their indices (#112). `voice` and `speed` are for
    the audio job (#71), `letter_pace` too: how fast the voice says letters it spells out,
    one of LETTER_PACES (#295). A term the paper defines is said in full the first
    `acronym_full_uses` times (1 to 5) it is heard in each `acronym_scope`, "chapter" or
    "audiobook", and read as printed after that (#1703). An item of a kind in
    `skipped_silently` (some of SILENT_KINDS, none of them switched off) is left out with no
    notice spoken (#2329). `footnote_hints` holds the user's own words before a note's text,
    one text per language (a key of WORDING), with `{number}` for its mark (#2334): given as
    a mapping or as pairs and kept as sorted pairs, so the settings stay hashable, and only
    where they differ from the language's own ("" speaks no hint). `subtitles` adds SRT and
    WebVTT files to the audiobook (#214, D-606). `plugins` false runs the built-in text steps
    only, without the installed text-step plugins (#667); like the chapters it belongs to
    one job and is not kept in the settings file. Without an `output_folder`, files go next
    to the source file. `ai` lets a model decide the readings the rules are unsure of (ADR
    0002), `ai_model` names the model, and `ai_limit` is the most the document's requests
    may cost in dollars, all of them counted: None sends none, "proposed" takes the limit
    worked out from the document. The limit is agreed for one job and never kept.
    """

    # BCP 47 tag ("en", "en-GB"); "" = the file's own, else guessed from the text ("en" or
    # "de", D-495)
    language: str = ""
    # UC-02 switches; "Footnote texts" starts off (D-142), so notes are read by default
    switched_off: frozenset[Category] = DEFAULT_SWITCHED_OFF
    skipped_silently: frozenset[Category] = frozenset()  # left out with no notice (#2329)
    chapters: tuple[int, ...] | EveryChapter | None = None
    voice: str = ""  # "" = the default voice (#71)
    speed: float = 1.0  # MIN_SPEED to MAX_SPEED (#71)
    letter_pace: str = "normal"  # a key of LETTER_PACES (#295)
    acronym_full_uses: int = 1  # hearings of a defined term said in full per scope (#1703)
    acronym_scope: str = "chapter"  # one of ACRONYM_SCOPES (#1703)
    footnote_hints: tuple[tuple[str, str], ...] = ()  # (language, hint), sorted (#2334)
    subtitles: bool = False  # .srt and .vtt next to the audio files (#214)
    plugins: bool = True  # the installed text-step plugins run too (#667)
    output_folder: Path | None = None
    ai: bool = False  # a model decides the unsure spots (#1645)
    ai_model: str = DEFAULT_MODEL  # a key of cost.PRICES
    ai_limit: float | Literal["proposed"] | None = None  # dollars for this document

    def __post_init__(self) -> None:
        if self.language and not _LANGUAGE.match(self.language):
            raise ValueError(f"language must be a tag like 'en' or 'en-GB', got {self.language!r}")
        switched_off = frozenset(self.switched_off)
        if not all(isinstance(category, Category) for category in switched_off):
            raise ValueError(f"switched_off must hold categories, got {sorted(switched_off)}")
        object.__setattr__(self, "switched_off", switched_off)
        silent = frozenset(self.skipped_silently)
        # a plain "code" equals its category, and is none
        if others := {
            kind for kind in silent if not isinstance(kind, Category) or kind not in SILENT_KINDS
        }:
            raise ValueError(
                f"skipped_silently must hold only {', '.join(sorted(SILENT_KINDS))}, "
                f"got {', '.join(sorted(map(str, others)))}"
            )
        if both := silent & switched_off:
            raise ValueError(
                f"a category is either switched off or skipped silently: {', '.join(sorted(both))}"
            )
        object.__setattr__(self, "skipped_silently", silent)
        if self.chapters is not None and not isinstance(self.chapters, EveryChapter):
            given = self.chapters
            if not all(isinstance(n, int) and not isinstance(n, bool) and n >= 0 for n in given):
                raise ValueError(f"chapters must be indices >= 0, got {sorted(given, key=str)}")
            # a set has no order: printed order; else the person's order, each chapter once
            ordered = sorted(given) if isinstance(given, Set) else dict.fromkeys(given)
            object.__setattr__(self, "chapters", tuple(ordered))
        if not isinstance(self.voice, str):
            raise ValueError(f"voice must be a name, got {self.voice!r}")
        speed = self.speed
        if (
            isinstance(speed, bool)
            or not isinstance(speed, int | float)
            or not math.isfinite(speed)
            or not MIN_SPEED <= speed <= MAX_SPEED
        ):
            raise ValueError(f"speed must be between {MIN_SPEED} and {MAX_SPEED}, got {speed!r}")
        object.__setattr__(self, "speed", float(speed))
        if not isinstance(self.letter_pace, str) or self.letter_pace not in LETTER_PACES:
            raise ValueError(
                f"letter_pace must be one of {', '.join(LETTER_PACES)}, got {self.letter_pace!r}"
            )
        uses = self.acronym_full_uses
        if isinstance(uses, bool) or not isinstance(uses, int) or uses not in ACRONYM_FULL_USES:
            raise ValueError(f"acronym_full_uses must be 1 to 5, got {uses!r}")
        if not isinstance(self.acronym_scope, str) or self.acronym_scope not in ACRONYM_SCOPES:
            raise ValueError(
                f"acronym_scope must be one of {', '.join(ACRONYM_SCOPES)}, "
                f"got {self.acronym_scope!r}"
            )
        object.__setattr__(self, "footnote_hints", _hints(self.footnote_hints))
        if not isinstance(self.subtitles, bool):
            raise ValueError(f"subtitles must be true or false, got {self.subtitles!r}")
        if not isinstance(self.plugins, bool):
            raise ValueError(f"plugins must be true or false, got {self.plugins!r}")
        if self.output_folder is not None:
            object.__setattr__(self, "output_folder", Path(self.output_folder))
        if not isinstance(self.ai, bool):
            raise ValueError(f"ai must be true or false, got {self.ai!r}")
        if not isinstance(self.ai_model, str) or self.ai_model not in PRICES:
            raise ValueError(f"ai_model must be one of {', '.join(PRICES)}, got {self.ai_model!r}")
        limit = self.ai_limit
        if limit is not None and limit != "proposed":
            if (
                isinstance(limit, bool)
                or not isinstance(limit, int | float)
                or not math.isfinite(limit)
                or limit < 0
            ):
                raise ValueError(
                    f"ai_limit must be dollars, 0 or more, or 'proposed', got {limit!r}"
                )
            object.__setattr__(self, "ai_limit", float(limit))

    @property
    def letter_speed(self) -> float:
        """The voice's `letter_speed` for the chosen `letter_pace` (#295)."""
        return LETTER_PACES[self.letter_pace]

    def footnote_hint(self, language: str) -> str | None:
        """The user's own footnote hint for a document in `language` ("en-GB" uses "en"),
        "" to speak none; None for the language's own words (#2334)."""
        return dict(self.footnote_hints).get(language.split("-", 1)[0].lower())


def _hints(given: object) -> tuple[tuple[str, str], ...]:
    """The footnote hints as the settings keep them, checked (#2334). White space at a
    hint's ends is never spoken, so it goes: two hints heard alike are one setting."""
    if not isinstance(given, Mapping | tuple):
        raise ValueError(f"footnote_hints must name a text for each language, got {given!r}")
    kept, problems = {}, []
    for language, hint in dict(given).items():
        if language not in WORDING:
            raise ValueError(
                f"footnote_hints takes a text for {', '.join(WORDING)}, got {language!r}"
            )
        if not isinstance(hint, str):
            raise ValueError(f"footnote_hints {language}: expected text, got {hint!r}")
        if problem := footnote_hint_problem(hint):
            # each language's, so that Settings can mark every field to put right (#2336)
            problems.append(f"footnote_hints {language}: {problem}")
        if hint.strip() != default_footnote_hint(language):
            kept[language] = hint.strip()
    if problems:
        raise ValueError(" ".join(problems))
    return tuple(sorted(kept.items()))


# One job's choices, never saved: the chosen chapters belong to one document (playbook 3.4),
# the plugin switch to one job (#667, #688), the spending limit to one job's requests (#1650).
ONE_JOB = ("chapters", "plugins", "ai_limit")
# The report and the job record keep what the job decides about the text and the speech: a
# folder is machine-specific, subtitles are a choice of which files are written (#1557),
# and the spending limit decides how much is asked, not how a spot reads (#1650).
NOT_RECORDED = ("subtitles", "output_folder", "ai_limit")
# Written after every other setting and only as far as the switch is on (`_form`).
_AI = ("ai", "ai_model", "ai_limit")
# Written only when not their default, so every file made before them reads as before, the
# made-with hash included (#1703).
_ONLY_CHANGED = ("skipped_silently", "acronym_full_uses", "acronym_scope", "footnote_hints")
SETTING_NAMES = tuple(field.name for field in fields(JobSettings))
SAVED_SETTINGS = tuple(name for name in SETTING_NAMES if name not in ONE_JOB)
_DEFAULTS = JobSettings()


def job_settings(saved: JobSettings, choices: Mapping[str, Any]) -> JobSettings:
    """The settings of one job: the saved settings with the job's choices on top (D-200,
    D-213). A setting not in `choices` keeps its saved value; one in it is set, None and ""
    included. The chapters, the plugin switch and the spending limit (ONE_JOB) are never
    taken from `saved`:
    left out, they are the defaults. A kind the job switches off is not skipped silently
    because it is saved so, nor the other way round: the job's choice wins. Raises
    ValueError for a wrong value, as JobSettings does, a kind in both choices included, and
    TypeError for a name that is not a setting."""
    under: dict[str, Any] = {name: getattr(_DEFAULTS, name) for name in ONE_JOB}
    for chosen, other in (
        ("switched_off", "skipped_silently"),
        ("skipped_silently", "switched_off"),
    ):
        if chosen in choices:
            under[other] = getattr(saved, other) - frozenset(choices[chosen])
    return replace(saved, **{**under, **choices})  # checks every value again


def saved_form(settings: JobSettings) -> dict[str, Any]:
    """The settings as the settings file keeps them: its version first, then every setting
    but one job's choices."""
    return {"version": CONFIG_VERSION, **_form(settings, SAVED_SETTINGS, saved=True)}


def record_form(settings: JobSettings) -> dict[str, Any]:
    """The settings as the report and the job records keep them (NOT_RECORDED left out);
    the made-with record takes it without the chapters (#1526)."""
    return _form(settings, tuple(name for name in SETTING_NAMES if name not in NOT_RECORDED))


def board_form(settings: JobSettings) -> dict[str, Any]:
    """The settings as the job board shows them: every one. Resume and Make it again send
    them back, so a job made again keeps its plugin switch (#688). Those the other forms
    name only when not their default and the AI switch are named here always: left out, the
    job made again would take the ones saved since (#2329, #2334, #2410)."""
    return _form(settings, SETTING_NAMES, always=(*_ONLY_CHANGED, "ai"))


def _form(
    settings: JobSettings,
    names: tuple[str, ...],
    saved: bool = False,
    always: tuple[str, ...] = (),
) -> dict[str, Any]:
    """The values of `names` as JSON keeps them, in the order of JobSettings' fields. The
    plugin switch comes after them and only when off, so every record made with the plugins
    reads as before (#667). The AI switch comes last and only when on, so every file made
    without it reads as before, the made-with hash included (#1650): the model with the
    switch on, the limit with it once it is set. The acronym settings (#1703), the
    kinds skipped silently (#2329) and the footnote hints (#2334) are written only when not
    their default. Those in `always` are written whatever they are. The settings file
    (`saved`) keeps a model chosen while the switch is off: there the model is written when
    it is not the default."""
    data = {
        name: dict(settings.footnote_hints)
        if name == "footnote_hints"
        else _plain(getattr(settings, name))
        for name in names
        if name != "plugins"
        and name not in _AI
        and (
            name not in _ONLY_CHANGED
            or name in always
            or getattr(settings, name) != getattr(_DEFAULTS, name)
        )
    }
    if "plugins" in names and not settings.plugins:
        data["plugins"] = False
    if settings.ai or "ai" in always:
        data["ai"] = settings.ai
    if settings.ai_model != DEFAULT_MODEL if saved else settings.ai:
        data["ai_model"] = settings.ai_model
    if "ai_limit" in names and settings.ai and settings.ai_limit is not None:
        data["ai_limit"] = settings.ai_limit
    return data


def _plain(value: object) -> object:
    if isinstance(value, frozenset):  # categories
        return sorted(str(item) for item in value)
    if isinstance(value, tuple | EveryChapter):
        return chapters_data(value)
    if isinstance(value, Path):
        return str(value)
    return value
