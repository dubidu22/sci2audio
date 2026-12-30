"""The way through a program's menus (#3110): "Settings > Privacy", "File -> Save As".

The sign between two menus was read "greater than" or heard as "right arrow"; a pause says it."""

from __future__ import annotations

import re

_CAPITAL = "A-Z\u00c4\u00d6\u00dc"
_SIGN = r"(?:>|-{1,2}>|\u2192|\u203a|\u21d2|\u279c|\u25b8|\u25b6)"
_JOINT = re.compile(rf"\s?{_SIGN}\s?")
_REST = r"(?:[^<>=;:,.!?\n()\u2192\u203a\u21d2\u279c\u25b8\u25b6-]|-(?!-?>)){1,40}?"
_QUOTE = "[\"'\u201c\u201d\u201e\u2018\u2019]"
_CUE = (
    r"(?:\b(?:[Gg]o(?:ing)?|[Nn]avigate|[Hh]ead|[Ss]witch)\sto|\b[Cc]lick(?:\son)?|\b[Oo]pen"
    r"|\b[Cc]hoose|\b[Ss]elect|\b[Pp]ress|\b[Tt]ap(?:\son)?|\b[Vv]ia|\b[Uu]nder|\b[Mm]enu"
    r"|\b(?:[Gg]ehe?n?|[Kk]licken?|[Tt]ippen?)(?:\sSie)?\s(?:zu|auf|in)|\b[\u00d6\u00f6]ffnen?(?:\sSie)?"
    r"|\b[Ww]\u00e4hlen?(?:\sSie)?|\b[Uu]nter|\b[\u00dc\u00fc]ber|\b[Mm]en\u00fc)\s(?:the\s|die\s|das\s|den\s)?"
)
_FIRST_MENU = (
    r"(?:Settings|Preferences|File|Edit|View|Insert|Tools|Options|System|Start|Home|Help|Menu|Window"
    r"|Format|Control\sPanel|Applications|Einstellungen|Systemeinstellungen|Datei|Bearbeiten|Ansicht"
    r"|Einf\u00fcgen|Extras|Optionen|Hilfe|Fenster|Systemsteuerung|Startseite)"
)
_PATH = re.compile(
    rf"(?:{_CUE}{_QUOTE}?(?=[{_CAPITAL}][^\W\d_])|(?<![\w>]){_QUOTE}?(?={_FIRST_MENU}{_QUOTE}?\s?{_SIGN}))"
    rf"(?P<way>[{_CAPITAL}]{_REST}(?:\s?{_SIGN}\s?(?={_QUOTE}?[{_CAPITAL}]\w){_REST}){{0,7}}"
    rf"\s?{_SIGN}\s?(?={_QUOTE}?[{_CAPITAL}]\w))"
)


def menu_joints(text: str) -> list[tuple[int, int]]:
    """The spans of the signs between the menus of each way through them."""
    if ">" not in text and not re.search(r"[\u2192\u203a\u21d2\u279c\u25b8\u25b6]", text):
        return []
    return [
        joint.span()
        for path in _PATH.finditer(text)
        for joint in _JOINT.finditer(text, *path.span("way"))
    ]
