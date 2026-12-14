"""The window's own View menu (#2324, #2325, spec #2294 decision 21): it switches the Listen
page's areas, resets its layout and opens Settings.

On macOS the items stand in the View menu pywebview makes itself, after its full-screen item
(`ViewMenu`): a `menu=` given to its window would take that menu and the Edit menu, and with
it Cmd-C, away. On Windows pywebview makes no menu of its own, so the window is made with a
`menu=` of the one View menu, which pywebview builds as a MenuStrip (`StripViewMenu`).
An item says what was chosen (`choose`), and the app then runs one fixed expression in the
page (`view_script`), which has the receiver (`windowView` in app.js). It goes that way
round only: the page has no bridge to Python, so the menu cannot know what is shown and its
items carry no check marks. The app asks each page it has loaded what it holds (`PAGE_STATE`)
and the items follow (`follow`).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import partial
from typing import Any

from sci2audio.web.i18n import Strings

# each item's name for the receiver in app.js, its string and its key on the Listen page, in
# the order of that page's own View menu (#2320)
ITEMS = (
    ("figures", "listen.view_figures", "g"),
    ("footnotes", "listen.view_footnotes", "b"),
    ("panel", "listen.panel", "p"),
    ("focus", "listen.focus", "f"),
    ("reset", "listen.view_reset", ""),
    ("settings", "listen.view_settings", ""),
)
SETTINGS = "settings"
EVERYWHERE = frozenset({"reset", SETTINGS})  # the others act on the Listen page only

# What the app asks a page: is it a Listen page that plays, with its areas, and are the keys
# on (#394)? JSON, so the window hands back one string, as the self test's question does.
PAGE_STATE = (
    "JSON.stringify({areas: document.getElementById('view-menu') !== null,"
    " keys: document.documentElement.dataset.keys !== 'off'})"
)

TARGET_CLASS = "Sci2audioViewMenu"  # Objective-C class names are one per process
FULL_SCREEN = "toggleFullScreen:"  # the action of the one item of pywebview's View menu


def view_script(view: str) -> str:
    """What an item runs in the page: the receiver, or nothing on a page that has none (the
    blank first page, the start link)."""
    return f"globalThis.windowView?.({json.dumps(view)})"


class ViewMenu:
    """The six items in pywebview's View menu (`appkit`: PyObjC's AppKit). Everything but
    the titles is Cocoa's, so `fill` and `follow` run on the main thread, where Cocoa calls
    `choose` too, which must not wait."""

    def __init__(self, appkit: Any, s: Strings, choose: Callable[[str], None]) -> None:
        self.appkit = appkit
        self.names = {view: s(key) for view, key, _ in ITEMS}
        self.choose = choose
        self.areas = False
        self.items: list[Any] = []
        self.titles: list[str] = []  # as read back from the menu, for the self test's report
        self.target: Any = None

    def fill(self) -> None:
        """Add the items. Raises LookupError where pywebview made no View menu."""
        menu = self._view_menu()
        # kept here: AppKit holds an item's target weakly, and pywebview's own handler
        # (`cocoa.menu_handler`) as a target is gone at once, the item then doing nothing
        self.target = self._target()
        items = [self._item(view) for view, _, _ in ITEMS]
        separator = self.appkit.NSMenuItem.separatorItem
        for item in (separator(), *items[:-1], separator(), items[-1]):
            menu.addItem_(item)
        self.items = items
        ours = [item for item in menu.itemArray() if str(item.action()) == "chooseView:"]
        self.titles = [str(item.title()) for item in ours]

    def follow(self, areas: bool, keys: bool) -> None:
        """A page has loaded: the area items are enabled where it has the areas, and show
        their keys where those act."""
        self.areas = areas
        for item, (_, _, key) in zip(self.items, ITEMS, strict=True):
            item.setKeyEquivalent_(key if areas and keys else "")

    def _view_menu(self) -> Any:
        """pywebview's View menu, known by its full-screen item: its title is in the
        system's or the interface's language."""
        for entry in self.appkit.NSApp.mainMenu().itemArray():
            menu = entry.submenu()
            if menu is not None and any(
                str(item.action()) == FULL_SCREEN for item in menu.itemArray()
            ):
                return menu
        raise LookupError("no View menu")

    def _item(self, view: str) -> Any:
        item = self.appkit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            self.names[view], "chooseView:", ""
        )
        item.setKeyEquivalentModifierMask_(0)  # the page's keys are bare letters, no Cmd
        item.setTarget_(self.target)
        item.setRepresentedObject_(view)
        return item

    def _target(self) -> Any:
        """The object Cocoa asks whether an item is enabled and tells that it was chosen. It
        answers for each item (`validateMenuItem:`) instead of the menu's auto-enabling
        being switched off, which would leave pywebview's full-screen item saying "Enter"
        in full screen."""

        def choose(target: Any, item: Any) -> None:
            if not self._is_its_key(item):
                self.choose(str(item.representedObject()))

        def validate(target: Any, item: Any) -> bool:
            return self.areas or str(item.representedObject()) in EVERYWHERE

        methods = {"chooseView_": choose, "validateMenuItem_": validate}
        return type(TARGET_CLASS, (self.appkit.NSObject,), methods).alloc().init()

    def _is_its_key(self, item: Any) -> bool:
        """Was the item chosen by a press of the key it shows? The page acts on its keys
        itself; one it left alone (typed into a list or a number field) comes back to the
        menu bar, and must do nothing. Return or Space on the open menu chooses an item."""
        event = self.appkit.NSApp.currentEvent()
        if event is None or event.type() != self.appkit.NSEventTypeKeyDown:
            return False
        key = str(item.keyEquivalent())
        return bool(key) and str(event.charactersIgnoringModifiers()).lower() == key


class StripViewMenu:
    """The View menu of the window's menu bar on Windows. pywebview builds it from `made`
    while it makes the window; `fill` and `follow` then set on its MenuStrip what pywebview's
    menus cannot say, so they run on the window's GUI thread. `choose` must not wait:
    pywebview calls it on a new thread for each click."""

    def __init__(self, s: Strings, choose: Callable[[str], None]) -> None:
        self.title = s("listen.view")
        self.names = {view: s(key) for view, key, _ in ITEMS}
        self.choose = choose
        self.items: dict[str, Any] = {}
        self.titles: list[str] = []  # as read back from the menu, for the self test's report

    def made(self, kinds: Any) -> Any:
        """The menu for the window's `menu=` (`kinds`: pywebview's module of menu classes)."""
        items = [kinds.MenuAction(self.names[v], partial(self.choose, v)) for v, _, _ in ITEMS]
        return kinds.Menu(self.title, [*items[:-1], kinds.MenuSeparator(), items[-1]])

    def fill(self, form: Any) -> None:
        """Reach the items in the window's form and set them for no page yet, keys shown.
        Raises LookupError where pywebview made no such menu."""
        views = {name: view for view, name in self.names.items()}
        entries = self._view_menu(form).DropDownItems
        found = {str(item.Text): item for item in entries if str(item.Text) in views}
        self.items = {views[title]: item for title, item in found.items()}
        self.follow(areas=False, keys=True)
        self.titles = list(found)

    def follow(self, areas: bool, keys: bool) -> None:
        """A page has loaded: the area items are enabled where it has the areas. Their keys
        are text only (`ShortcutKeyDisplayString`, never `ShortcutKeys`), as the page acts on
        them itself, and go while the person has the keys switched off."""
        for view, _, key in ITEMS:
            item = self.items[view]
            item.Enabled = areas or view in EVERYWHERE
            item.ShortcutKeyDisplayString = key.upper() if keys else ""

    def _view_menu(self, form: Any) -> Any:
        for control in form.Controls:
            for entry in getattr(control, "Items", ()):  # only the menu bar has any
                if str(entry.Text) == self.title:
                    return entry
        raise LookupError("no View menu")
