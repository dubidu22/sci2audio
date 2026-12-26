"""Format settings differences for the settings-changed card in the interface's language
(#2469): every setting and value is named in the words of Prepare (or Settings), with no
record key, no raw voice id, and no "default" for something the person can name."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sci2audio.app.cost import DEFAULT_MODEL, MODEL_NAMES
from sci2audio.app.settings import SILENT_KINDS
from sci2audio.output import OutputSettings
from sci2audio.textprep import DEFAULT_SWITCHED_OFF, WORDING, Category, default_footnote_hint
from sci2audio.voices import PACKS, VOICES, qwen
from sci2audio.web.i18n import Strings

# Every recorded JobSettings field and OutputSettings field handled here. A unit test checks
# these against JobSettings and OutputSettings so a newly added setting cannot be forgotten.
HANDLED_SETTINGS = frozenset(
    {
        "language",
        "switched_off",
        "skipped_silently",
        "voice",
        "speed",
        "letter_pace",
        "acronym_full_uses",
        "acronym_scope",
        "footnote_hints",
        "plugins",
        "ai",
        "ai_model",
    }
)
HANDLED_OUTPUT = frozenset(
    {
        "mp3",
        "m4b",
        "subtitles",
        "chapter_pause",
        "heading_pause",
        "paragraph_pause",
        "pause_edit",
        "clause_pause",
        "sentence_pause",
        "mp3_bitrate",
        "aac_bitrate",
    }
)

_VOICE_NAMES = {voice.id: voice.name for voice in (*VOICES, *qwen.QWEN)}
_OUTPUT_DEFAULTS = OutputSettings()
_PAUSE_KEYS = {
    "chapter_pause": "making.diff_chapter_pause",
    "heading_pause": "making.diff_heading_pause",
    "paragraph_pause": "making.diff_paragraph_pause",
    "pause_edit": "making.diff_pause_edit",
    "clause_pause": "making.diff_clause_pause",
    "sentence_pause": "making.diff_sentence_pause",
}
_BITRATE_KEYS = {
    "mp3_bitrate": "making.diff_mp3_bitrate",
    "aac_bitrate": "making.diff_aac_bitrate",
}


def format_settings_changes(
    old: Mapping[str, Any], new: Mapping[str, Any], s: Strings
) -> list[str]:
    """The differences between two made-with records (`MadeWith.raw`), in the words of
    Prepare and Settings, in `s`'s language."""
    lines: list[str] = []
    old_settings = _mapping(old.get("settings"))
    new_settings = _mapping(new.get("settings"))

    _add_language(lines, old_settings, new_settings, s)
    _add_categories(lines, old_settings, new_settings, s)
    _add_acronyms(lines, old_settings, new_settings, s)
    _add_footnote_hints(lines, old_settings, new_settings, s)
    _add_voice(lines, old, new, old_settings, new_settings, s)
    _add_speed(lines, old_settings, new_settings, s)
    _add_letter_pace(lines, old_settings, new_settings, s)
    _add_plugins(lines, old_settings, new_settings, s)
    _add_ai(lines, old_settings, new_settings, s)
    _add_output(lines, _mapping(old.get("output")), _mapping(new.get("output")), s)
    _add_book(lines, old.get("book"), new.get("book"), s)
    return lines


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _line(s: Strings, setting: str, before: str, after: str) -> str:
    return s("making.diff_line", setting=setting, before=before, after=after)


def _language_name(tag: str, s: Strings) -> str:
    if not tag:
        return s("making.diff_auto")
    primary = tag.split("-", 1)[0].lower()
    if primary == tag.lower() and primary in PACKS:
        return s(f"pack.{primary}")
    return tag


def _add_language(
    lines: list[str], old: Mapping[str, Any], new: Mapping[str, Any], s: Strings
) -> None:
    before, after = str(old.get("language") or ""), str(new.get("language") or "")
    if before != after:
        lines.append(
            _line(s, s("check.language"), _language_name(before, s), _language_name(after, s))
        )


def _category_short_name(category: Category, s: Strings) -> str:
    label = s.table.get(f"category.{category}", category.label)
    return label.split(":", 1)[0] if ":" in label else label


def _category_set(data: Mapping[str, Any], key: str, default: frozenset[str]) -> frozenset[str]:
    raw = data.get(key)
    if raw is None:
        return default
    if isinstance(raw, list | tuple | set | frozenset):
        return frozenset(str(item) for item in raw)
    return default


def _add_categories(
    lines: list[str], old: Mapping[str, Any], new: Mapping[str, Any], s: Strings
) -> None:
    default_off = frozenset(str(c) for c in DEFAULT_SWITCHED_OFF)
    old_off = _category_set(old, "switched_off", default_off)
    new_off = _category_set(new, "switched_off", default_off)
    old_silent = _category_set(old, "skipped_silently", frozenset())
    new_silent = _category_set(new, "skipped_silently", frozenset())

    for category in Category:
        cid = str(category)
        if category in SILENT_KINDS:
            before = "printed" if cid in old_off else "silent" if cid in old_silent else "notice"
            after = "printed" if cid in new_off else "silent" if cid in new_silent else "notice"
            if before != after:
                lines.append(
                    _line(
                        s,
                        s(f"category_silent.{category}"),
                        s(f"check.choice_{before}"),
                        s(f"check.choice_{after}"),
                    )
                )
        else:
            before_on = cid not in old_off
            after_on = cid not in new_off
            if before_on != after_on:
                lines.append(
                    _line(
                        s,
                        _category_short_name(category, s),
                        s("listen.change_on") if before_on else s("listen.change_off"),
                        s("listen.change_on") if after_on else s("listen.change_off"),
                    )
                )


def _add_acronyms(
    lines: list[str], old: Mapping[str, Any], new: Mapping[str, Any], s: Strings
) -> None:
    before_uses = int(old.get("acronym_full_uses", 1))
    after_uses = int(new.get("acronym_full_uses", 1))
    if before_uses != after_uses:
        lines.append(
            _line(
                s,
                s("check.acronym_full_uses"),
                s("check.acronym_full_uses_option", n=before_uses),
                s("check.acronym_full_uses_option", n=after_uses),
            )
        )
    before_scope = str(old.get("acronym_scope", "chapter"))
    after_scope = str(new.get("acronym_scope", "chapter"))
    if before_scope != after_scope:
        lines.append(
            _line(
                s,
                s("check.acronym_scope"),
                s.table.get(f"check.acronym_scope_{before_scope}", before_scope),
                s.table.get(f"check.acronym_scope_{after_scope}", after_scope),
            )
        )


def _hint_text(language: str, hint: str | None, s: Strings) -> str:
    if hint is None:
        text = default_footnote_hint(language) if language in WORDING else ""
    else:
        text = hint
    if not text:
        return s("making.diff_none")
    return s("making.diff_quoted", text=text)


def _add_footnote_hints(
    lines: list[str], old: Mapping[str, Any], new: Mapping[str, Any], s: Strings
) -> None:
    old_hints = _mapping(old.get("footnote_hints"))
    new_hints = _mapping(new.get("footnote_hints"))
    for language in sorted({*old_hints, *new_hints}):
        before = old_hints.get(language)
        after = new_hints.get(language)
        if before != after:
            label = f"{s('settings.footnote_hint')} ({_language_name(language, s)})"
            lines.append(
                _line(
                    s,
                    label,
                    _hint_text(language, str(before) if before is not None else None, s),
                    _hint_text(language, str(after) if after is not None else None, s),
                )
            )


def _actual_voice(record: Mapping[str, Any]) -> tuple[str, str, str]:
    voice = record.get("voice")
    if isinstance(voice, list | tuple) and len(voice) >= 3:
        return str(voice[0]), str(voice[1]), str(voice[2])
    return "", "", ""


def _voice_name(voice_id: str) -> str:
    return _VOICE_NAMES.get(voice_id, voice_id)


def _add_voice(
    lines: list[str],
    old: Mapping[str, Any],
    new: Mapping[str, Any],
    old_settings: Mapping[str, Any],
    new_settings: Mapping[str, Any],
    s: Strings,
) -> None:
    old_engine, old_ver, old_spoken = _actual_voice(old)
    new_engine, new_ver, new_spoken = _actual_voice(new)
    # When one run left `settings.voice` empty (so the default voice spoke) and the other
    # explicitly named that same voice, the spoken voice is identical: report no voice change.
    old_id = str(old_settings.get("voice") or "") or old_spoken
    new_id = str(new_settings.get("voice") or "") or new_spoken
    if old_id != new_id:
        lines.append(_line(s, s("voice.choose"), _voice_name(old_id), _voice_name(new_id)))
    elif (old_engine, old_ver) != (new_engine, new_ver) and (old_ver or new_ver):
        label = s("making.diff_voice_version", name=_voice_name(old_id))
        before = f"{old_engine} {old_ver}".strip() if old_engine != new_engine else old_ver
        after = f"{new_engine} {new_ver}".strip() if old_engine != new_engine else new_ver
        lines.append(_line(s, label, before, after))


def _add_speed(
    lines: list[str], old: Mapping[str, Any], new: Mapping[str, Any], s: Strings
) -> None:
    before = float(old.get("speed", 1.0))
    after = float(new.get("speed", 1.0))
    if before != after:
        lines.append(
            _line(
                s,
                s("voice.speed"),
                s("voice.speed_value", value=s.number(before)),
                s("voice.speed_value", value=s.number(after)),
            )
        )


def _add_letter_pace(
    lines: list[str], old: Mapping[str, Any], new: Mapping[str, Any], s: Strings
) -> None:
    before = str(old.get("letter_pace", "normal"))
    after = str(new.get("letter_pace", "normal"))
    if before != after:
        lines.append(
            _line(
                s,
                s("voice.letter_pace"),
                s.table.get(f"voice.letter_pace_{before}", before),
                s.table.get(f"voice.letter_pace_{after}", after),
            )
        )


def _add_plugins(
    lines: list[str], old: Mapping[str, Any], new: Mapping[str, Any], s: Strings
) -> None:
    before = bool(old.get("plugins", True))
    after = bool(new.get("plugins", True))
    if before != after:
        lines.append(
            _line(
                s,
                s("making.diff_plugins"),
                s("listen.change_on") if before else s("listen.change_off"),
                s("listen.change_on") if after else s("listen.change_off"),
            )
        )


def _add_ai(lines: list[str], old: Mapping[str, Any], new: Mapping[str, Any], s: Strings) -> None:
    before_ai = bool(old.get("ai", False))
    after_ai = bool(new.get("ai", False))
    if before_ai != after_ai:
        lines.append(
            _line(
                s,
                s("ai.title"),
                s("listen.change_on") if before_ai else s("listen.change_off"),
                s("listen.change_on") if after_ai else s("listen.change_off"),
            )
        )
    before_model = str(old.get("ai_model", DEFAULT_MODEL))
    after_model = str(new.get("ai_model", DEFAULT_MODEL))
    if before_ai and after_ai and before_model != after_model:
        lines.append(
            _line(
                s,
                s("making.diff_ai_model"),
                MODEL_NAMES.get(before_model, before_model),
                MODEL_NAMES.get(after_model, after_model),
            )
        )


def _format_name(mp3: bool, m4b: bool, s: Strings) -> str:
    if mp3 and m4b:
        return s("making.diff_format_both")
    if m4b:
        return s("making.diff_format_book_only")
    return s("making.diff_format_chapters_only")


def _add_output(
    lines: list[str], old: Mapping[str, Any], new: Mapping[str, Any], s: Strings
) -> None:
    old_mp3 = bool(old.get("mp3", _OUTPUT_DEFAULTS.mp3))
    new_mp3 = bool(new.get("mp3", _OUTPUT_DEFAULTS.mp3))
    old_m4b = bool(old.get("m4b", _OUTPUT_DEFAULTS.m4b))
    new_m4b = bool(new.get("m4b", _OUTPUT_DEFAULTS.m4b))
    if (old_mp3, old_m4b) != (new_mp3, new_m4b):
        lines.append(
            _line(
                s,
                s("making.diff_format"),
                _format_name(old_mp3, old_m4b, s),
                _format_name(new_mp3, new_m4b, s),
            )
        )
    old_sub = bool(old.get("subtitles", _OUTPUT_DEFAULTS.subtitles))
    new_sub = bool(new.get("subtitles", _OUTPUT_DEFAULTS.subtitles))
    if old_sub != new_sub:
        lines.append(
            _line(
                s,
                s("making.diff_subtitles"),
                s("listen.change_on") if old_sub else s("listen.change_off"),
                s("listen.change_on") if new_sub else s("listen.change_off"),
            )
        )
    for field, key in _PAUSE_KEYS.items():
        default = getattr(_OUTPUT_DEFAULTS, field)
        before = float(old.get(field, default))
        after = float(new.get(field, default))
        if before != after:
            lines.append(
                _line(
                    s,
                    s(key),
                    s("making.diff_seconds", value=s.number(before)),
                    s("making.diff_seconds", value=s.number(after)),
                )
            )
    for field, key in _BITRATE_KEYS.items():
        default = getattr(_OUTPUT_DEFAULTS, field)
        before = str(old.get(field, default))
        after = str(new.get(field, default))
        if before != after:
            lines.append(_line(s, s(key), before, after))


def _add_book(lines: list[str], old: Any, new: Any, s: Strings) -> None:
    if not (isinstance(old, list | tuple) and isinstance(new, list | tuple)):
        return
    if len(old) >= 1 and len(new) >= 1 and old[0] != new[0]:
        lines.append(_line(s, s("making.diff_book_title"), str(old[0]), str(new[0])))
    if len(old) >= 2 and len(new) >= 2 and list(old[1]) != list(new[1]):
        before = ", ".join(str(a) for a in old[1]) or s("making.diff_none")
        after = ", ".join(str(a) for a in new[1]) or s("making.diff_none")
        lines.append(_line(s, s("making.diff_book_authors"), before, after))
    if len(old) >= 3 and len(new) >= 3 and old[2] != new[2]:
        lines.append(
            _line(
                s,
                s("making.diff_book_language"),
                _language_name(str(old[2]), s),
                _language_name(str(new[2]), s),
            )
        )
