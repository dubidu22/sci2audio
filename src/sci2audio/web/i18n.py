"""The interface's languages (#79, D-288 to D-290): one string table per language.

Every string a person reads comes from `strings/<language>.toml` (D-256); German mirrors
the English keys exactly and nothing falls back to English at run time (D-289). A page's
language is the switch's cookie, else the browser's `Accept-Language`, else English
(D-288). There is no "current language" anywhere: each request gets its own `Strings`.
"""

from __future__ import annotations

import json
import math
import re
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from typing import Any

from starlette.requests import Request
from starlette.responses import Response

LANGUAGES = ("en", "de")
DEFAULT_LANGUAGE = "en"

# The language the person chose with the switch. Deliberately not named after the port,
# unlike the start-up cookie (D-193): cookies ignore ports, so the choice survives the next
# server run. It holds "en" or "de" and nothing else (D-288).
COOKIE = "sci2audio-language"
COOKIE_AGE = 365 * 24 * 60 * 60  # one year, in seconds

# The appearance and the sentence announcements chosen on the Settings page (#388, D-671):
# cookies like the language's, for an interface-only choice that grants nothing. Each holds
# one of its own values and nothing else; anything else counts as the default.
THEME_COOKIE = "sci2audio-theme"
THEMES = ("system", "light", "dark")
# whether the Listen page keeps the sentence being read in the middle of the window (#2624),
# on unless switched off; off, it moves only for a jump the listener makes
SCROLL_COOKIE = "sci2audio-scroll"
SCROLL = ("on", "off")
ANNOUNCE_COOKIE = "sci2audio-announce"
ANNOUNCE = ("off", "on")
# the page-wide single keys (#394): on unless switched off; Esc and the rail's
# Keyboard shortcuts item work either way
KEYS_COOKIE = "sci2audio-keys"
KEYS = ("on", "off")
# the short sounds: one when something is captured (#397), and the one for an item skipped
# silently where that cue is chosen (#2341); on unless switched off, as the design
SOUNDS_COOKIE = "sci2audio-sounds"
SOUNDS = ("on", "off")
# what the Listen page gives when the voice passes an item skipped silently (#2340, spec #2294
# decision 17), the default first: such an item gives no other sign of itself
SILENT_CUE_COOKIE = "sci2audio-silent-cue"
SILENT_CUES = ("flash", "sound", "none")
# the player's playback speed (#651): a number with two decimals within the player's range;
# anything else counts as 1, and a number outside the range as its nearest limit
PLAYER_SPEED_COOKIE = "sci2audio-player-speed"
PLAYER_MIN_SPEED = 0.5
PLAYER_MAX_SPEED = 3.0
# how the listener left the figures pane on the Listen page, for every document (#2317, spec
# #2294 decision 22): its state, and once they sized it its width as a whole percent of the
# window, at most the pane's 60%: "minimised" or "shown:35". Anything else is no choice.
FIGURES_PANE_COOKIE = "sci2audio-figures-pane"
AREA_STATES = ("shown", "minimised")
PANE_MAX_SHARE = 60
# and the footnote strip the same way, its height as a whole percent of the window's height,
# at most the strip's 40% (#2318): a cookie of its own, so neither area's choice moves the other
FOOTNOTE_STRIP_COOKIE = "sci2audio-footnote-strip"
STRIP_MAX_SHARE = 40
# whether Skip footnotes is on on the Listen page, for every document (#2308, spec #2294
# decision 11): off unless the listener switched it on
SKIP_NOTES_COOKIE = "sci2audio-skip-footnotes"
SKIP_NOTES = ("off", "on")

PLURAL_FORMS = ("one", "other")  # the CLDR forms English and German share (D-290)

# what the script reads from the page's data block
SCRIPT_KEYS = (
    "js.",
    "phase.",
    "error.",
    "make.needs_",
    "overview.count",
    "ai.",  # the spending limit on Prepare (#1659)
    "job.state_",
    "voice.speed_value",
    "listen.speed_value",  # the player's speed (#651)
    "speed.",
    "common.decimal",
    "common.details",
    "common.megabytes",  # sizes, as Strings.size writes them (#391)
    "common.kilobytes",
    "common.bytes",
    "making.speaking",  # the job card's headline (#391)
    "making.saving",  # ... while a chapter's files are written (#1054)
    "making.chapter_part",  # the chapter being spoken (#1054)
    "paper.listen",  # the Listen tab, a link once a chapter is playable (#1054)
    "making.cancel_size",
    "player.",
    "capture.",  # the captures on the Listen page (#397)
    "library.notes",  # the shelf's flag strip there, drawn again as captures change (#962)
    "library.quotes",
    "library.marks",
    "captures.",  # the Captures page, filtered in place (#398)
    "export.",  # its files, saved from the page (#399)
    "remove.removing",
    "remove.done",
    "remove.stays",  # and remove.stays_folder, remove.stays_earlier
    "remove.deleted",  # what the removal did with the audiobook files (#470)
    "remove.kept_some",
    "remove.kept_folder",
    "shelf.",
    "library.search_none",  # the search, filtered in place (#416)
    "library.sub",
    "nav.document",  # and nav.documents: the word after the rail's count (#1821)
    "settings.saved",
    "settings.saving",
    "regenerate.first_ready",  # Listen opened during Regenerate: first new chapter ready (#2500)
    "regenerate.reload",
)


def _flatten(table: Mapping[str, Any], prefix: str = "") -> dict[str, str]:
    flat: dict[str, str] = {}
    for key, value in table.items():
        name = f"{prefix}{key}"
        if isinstance(value, Mapping):
            flat.update(_flatten(value, f"{name}."))
        else:
            flat[name] = str(value)
    return flat


@cache
def load_table(language: str) -> Mapping[str, str]:
    """One language's table as `section.key` → text (a plural as `key.one`, `key.other`)."""
    if language not in LANGUAGES:
        raise ValueError(f"no interface language {language!r}")
    text = (files("sci2audio.web") / "strings" / f"{language}.toml").read_text(encoding="utf-8")
    return _flatten(tomllib.loads(text))


def plural_form(n: int | float) -> str:
    """`one` for exactly 1, else `other`: the rule of both English and German."""
    return "one" if n == 1 else "other"


@dataclass(frozen=True)
class Strings:
    """The interface texts of one language."""

    language: str
    table: Mapping[str, str]

    def t(self, key: str, /, **values: Any) -> str:
        """The text `key` with its placeholders filled in (escaped later by Jinja).

        A key with plural forms picks `one` or `other` by the value `n`.
        """
        text = self.table.get(key)
        if text is None and "n" in values:
            text = self.table.get(f"{key}.{plural_form(values['n'])}")
        if text is None:
            raise KeyError(key)
        return text.format(**values) if values else text

    def __call__(self, key: str, /, **values: Any) -> str:
        return self.t(key, **values)

    def number(self, value: float, places: int = 2) -> str:
        """A decimal number with the language's decimal sign, without trailing zeros and
        without digit grouping (D-290)."""
        text = f"{value:.{places}f}".rstrip("0").rstrip(".") if places else f"{value:.0f}"
        return text.replace(".", self.table["common.decimal"])

    def fixed(self, value: float, places: int = 2) -> str:
        """A decimal number with exactly `places` decimals and the language's decimal sign:
        a speed keeps its width as it changes (#651)."""
        return f"{value:.{places}f}".replace(".", self.table["common.decimal"])

    def size(self, n: int) -> str:
        """A file size in bytes, KB or MB (decimal units, as the voice page lists them)."""
        if n >= 1_000_000:
            return self.t("common.megabytes", n=self.number(n / 1_000_000, 1))
        if n >= 1000:
            return self.t("common.kilobytes", n=round(n / 1000))
        return self.t("common.bytes", n=n)

    def script_json(self) -> str:
        """The strings the script uses, as JSON for the page's data block."""
        return data_block({k: v for k, v in self.table.items() if k.startswith(SCRIPT_KEYS)})


def data_block(data: Any) -> str:
    """`data` as JSON for a `<script type="application/json">` block. `<`, `>` and `&`
    are written as JSON escapes, so no text in it (`</script>`, `<!--<script>`) can
    change how the browser parses the page; JSON.parse reads the same data back."""
    text = json.dumps(data, ensure_ascii=False)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


_KNOWN = {code: code for code in LANGUAGES}


def known_language(text: str | None) -> str | None:
    """The interface language `text` names, taken from `LANGUAGES` itself, or None: what
    goes into the cookie is never the request's own text."""
    return _KNOWN.get(text) if text else None


_THEMES = {theme: theme for theme in THEMES}
_SCROLL = {value: value for value in SCROLL}
_ANNOUNCE = {value: value for value in ANNOUNCE}
_KEYS = {value: value for value in KEYS}
_SOUNDS = {value: value for value in SOUNDS}
_SILENT_CUES = {cue: cue for cue in SILENT_CUES}


def known_theme(text: str | None) -> str | None:
    """The appearance `text` names, taken from `THEMES` itself, or None."""
    return _THEMES.get(text) if text else None


def known_scroll(text: str | None) -> str | None:
    """`on` or `off` from `SCROLL` itself, or None."""
    return _SCROLL.get(text) if text else None


def known_announce(text: str | None) -> str | None:
    """`on` or `off` from `ANNOUNCE` itself, or None."""
    return _ANNOUNCE.get(text) if text else None


def known_keys(text: str | None) -> str | None:
    """`on` or `off` from `KEYS` itself, or None."""
    return _KEYS.get(text) if text else None


def known_sounds(text: str | None) -> str | None:
    """`on` or `off` from `SOUNDS` itself, or None."""
    return _SOUNDS.get(text) if text else None


def known_silent_cue(text: str | None) -> str | None:
    """The cue for an item skipped silently `text` names, from `SILENT_CUES` itself, or None."""
    return _SILENT_CUES.get(text) if text else None


def known_skip_notes(text: str | None) -> bool:
    """Whether `text` switches Skip footnotes on: `on` itself, nothing else (#2308)."""
    return text == SKIP_NOTES[1]


def known_player_speed(text: str | None) -> float | None:
    """The player speed `text` holds, rounded to 0.01 and kept within the player's range,
    or None for text that is not a finite number (#651)."""
    if not text or len(text) > 16:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return round(min(max(value, PLAYER_MIN_SPEED), PLAYER_MAX_SPEED), 2)


@dataclass(frozen=True)
class AreaChoice:
    """How the listener left an area beside the text (#2317): folded to its bar or not, and
    its size in whole percent of the window, None for its default size."""

    minimised: bool
    size: int | None = None


_AREA = re.compile(r"(shown|minimised)(?::([1-9][0-9]?))?")


def known_area(text: str | None, most: int) -> AreaChoice | None:
    """The choice `text` holds, written as `area_text` writes it with a size of at most
    `most`, or None for anything else, a size out of range included (#2317)."""
    found = _AREA.fullmatch(text) if text else None
    if found is None:
        return None
    size = None if found[2] is None else int(found[2])
    if size is not None and size > most:
        return None
    return AreaChoice(minimised=found[1] == "minimised", size=size)


def chosen_area(state: str, size: str, most: int) -> AreaChoice | None:
    """The choice a form names by its state and its size, empty for the default size, or None
    where either is not a known value (#2321)."""
    if state not in AREA_STATES:
        return None
    return known_area(f"{state}:{size}" if size else state, most)


def area_text(choice: AreaChoice) -> str:
    """An area's choice as its cookie keeps it: the state, then a colon and the size."""
    state = AREA_STATES[choice.minimised]
    return state if choice.size is None else f"{state}:{choice.size}"


def forget_layout(response: Response) -> None:
    """Reset layout (#2322, spec #2294 decision 22): the answer expires both areas' cookies, so
    no choice is left and the next Listen page opens in its default layout. They are expired
    with the flags they were set with, the page's script being unable to reach them."""
    for cookie in (FIGURES_PANE_COOKIE, FOOTNOTE_STRIP_COOKIE):
        response.delete_cookie(cookie, path="/", samesite="strict", httponly=True)


def player_speed_text(value: float) -> str:
    """A player speed as the cookie keeps it: two decimals, a dot."""
    return f"{value:.2f}"


def theme_of(request: Request) -> str:
    """The appearance of a request's page: the Settings cookie, else as the system."""
    return known_theme(request.cookies.get(THEME_COOKIE)) or "system"


def scroll_of(request: Request) -> bool:
    """Whether the Listen page keeps the sentence being read in the middle (#2624). On unless
    the person switched it off."""
    return known_scroll(request.cookies.get(SCROLL_COOKIE)) != "off"


def announce_of(request: Request) -> bool:
    """Whether the Listen page announces each sentence (#388; read by #392). Off unless
    the person switched it on."""
    return known_announce(request.cookies.get(ANNOUNCE_COOKIE)) == "on"


def keys_of(request: Request) -> bool:
    """Whether the page-wide single keys work (#394). On unless the person
    switched them off."""
    return known_keys(request.cookies.get(KEYS_COOKIE)) != "off"


def sounds_of(request: Request) -> bool:
    """Whether the Listen page plays its short sounds (#397): on each capture, and for an item
    skipped silently where that cue is chosen (#2341). On unless the person switched it off."""
    return known_sounds(request.cookies.get(SOUNDS_COOKIE)) != "off"


def silent_cue_of(request: Request) -> str:
    """The cue the Listen page gives for an item skipped silently (#2340): the one chosen on
    the Settings page, else a flash of the figures pane."""
    return known_silent_cue(request.cookies.get(SILENT_CUE_COOKIE)) or SILENT_CUES[0]


def player_speed_of(request: Request) -> float:
    """The speed the Listen page starts at (#651): the one last chosen, else 1."""
    return known_player_speed(request.cookies.get(PLAYER_SPEED_COOKIE)) or 1.0


def skip_notes_of(request: Request) -> bool:
    """Whether the Listen page opens with Skip footnotes on (#2308): off unless the listener
    switched it on, on any document."""
    return known_skip_notes(request.cookies.get(SKIP_NOTES_COOKIE))


def figures_pane_of(request: Request) -> AreaChoice | None:
    """How the listener last left the figures pane (#2317), or None before any choice."""
    return known_area(request.cookies.get(FIGURES_PANE_COOKIE), PANE_MAX_SHARE)


def footnote_strip_of(request: Request) -> AreaChoice | None:
    """How the listener last left the footnote strip (#2318), or None before any choice."""
    return known_area(request.cookies.get(FOOTNOTE_STRIP_COOKIE), STRIP_MAX_SHARE)


def strings(language: str) -> Strings:
    return Strings(language, load_table(language))


_RANGE = re.compile(r"^\s*([A-Za-z]{1,8})(?:-[A-Za-z0-9]{1,8})*\s*(?:;\s*q\s*=\s*([0-9.]+))?\s*$")


def from_accept_language(header: str | None) -> str | None:
    """The first interface language among the browser's languages, by their weights."""
    if not header:
        return None
    ranked: list[tuple[float, int, str]] = []
    for position, part in enumerate(header.split(",")[:32]):
        match = _RANGE.match(part)
        if match is None:
            continue
        try:
            weight = float(match[2]) if match[2] is not None else 1.0
        except ValueError:
            continue
        primary = match[1].lower()
        if weight > 0 and primary in LANGUAGES:
            ranked.append((-weight, position, primary))
    return min(ranked)[2] if ranked else None


def language_from(cookies: Iterable[str | None], accept_language: str | None) -> str:
    """The page language from the switch cookie's values, else from the browser's
    `Accept-Language`, else English (D-288)."""
    for value in cookies:
        chosen = known_language(value)
        if chosen is not None:
            return chosen
    return from_accept_language(accept_language) or DEFAULT_LANGUAGE


def language_of(request: Request) -> str:
    """The page language of a request (D-288)."""
    return language_from([request.cookies.get(COOKIE)], request.headers.get("accept-language"))


def strings_of(request: Request) -> Strings:
    return strings(language_of(request))


def local_path(back: str | None) -> str:
    """Where the switch sends the browser back: a path on this server, never elsewhere."""
    if (
        not back
        or not back.startswith("/")
        or back.startswith("//")
        or "\\" in back
        or any(ord(c) < 0x20 or ord(c) == 0x7F for c in back)
    ):
        return "/"
    # Rebuilt on this server's root rather than passed on as given: the same path, in a
    # shape code scanning knows cannot name another host (CodeQL py/url-redirection).
    return "/" + back[1:]
