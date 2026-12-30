"""The boxes Markdown draws and a text shows as typed (#3033): a note box ("> [!NOTE]", as
GitHub, GitLab and Obsidian draw it) is "Note:" and the box of a task ("- [x] tested") "Done:".
The voices are silent on the brackets and the "!", so "[!NOTE] The API" was heard as "note the
API"."""

from __future__ import annotations

import re
from collections.abc import Iterator

from sci2audio.textprep.short_forms import ShortForm

_NOTES = {
    "en": {
        **{"note": "Note", "abstract": "Summary", "summary": "Summary", "tldr": "Summary"},
        **{"info": "Information", "todo": "To do", "tip": "Tip", "hint": "Hint"},
        **{"important": "Important", "success": "Success", "done": "Done", "faq": "Question"},
        **{"question": "Question", "help": "Help", "warning": "Warning", "caution": "Caution"},
        **{"attention": "Attention", "failure": "Failure", "missing": "Missing"},
        **{"danger": "Danger", "error": "Error", "bug": "Bug", "example": "Example"},
        **{"quote": "Quote", "cite": "Quote"},
    },
    "de": {
        **{"note": "Hinweis", "abstract": "Zusammenfassung", "summary": "Zusammenfassung"},
        **{"tldr": "Zusammenfassung", "info": "Information", "todo": "Zu erledigen"},
        **{"tip": "Tipp", "hint": "Hinweis", "important": "Wichtig", "success": "Erfolg"},
        **{"done": "Erledigt", "faq": "Frage", "question": "Frage", "help": "Hilfe"},
        **{"warning": "Warnung", "caution": "Vorsicht", "attention": "Achtung"},
        **{"failure": "Fehlschlag", "missing": "Fehlt", "danger": "Gefahr", "error": "Fehler"},
        **{"bug": "Fehler", "example": "Beispiel", "quote": "Zitat", "cite": "Zitat"},
    },
}
_TASKS = {"en": ("To do", "Done"), "de": ("Offen", "Erledigt")}
# Obsidian folds a box with a "+" or "-" after it
_NOTE_BOX = re.compile(r"\s*(?P<box>\[!(?P<kind>[A-Za-z]+)\][+-]?)(?=\s|\Z)")
_TASK_BOX = re.compile(r"\s*(?P<box>\[(?P<mark>[ \u00a0xX])\])(?=\s)")


def boxes(text: str, language: str, *, in_a_task_list: bool) -> Iterator[ShortForm]:
    """The box a block of text starts with, in words. A task's is one only in a Markdown list:
    elsewhere "[x] is the integer part of x" may start a block."""
    note = _NOTE_BOX.match(text)
    if note is not None and (word := _NOTES[language].get(note["kind"].lower())) is not None:
        yield ShortForm(*note.span("box"), f"{word}:")
    task = _TASK_BOX.match(text) if in_a_task_list else None
    if task is not None:
        yield ShortForm(*task.span("box"), f"{_TASKS[language][task['mark'] in 'xX']}:")
