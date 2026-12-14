"""The window's own View menu (#2324, #2325, spec #2294 decision 21): it switches the Listen
page's areas, resets its layout and opens Settings. It speaks the interface's language, and
so do the menus pywebview makes itself on macOS (`speak`, #2326).

On macOS the items stand in the View menu pywebview makes itself, after its full-screen item
(`ViewMenu`): a `menu=` given to its window would take that menu and the Edit menu, and with
it Cmd-C, away. On Windows pywebview makes no menu of its own, so the window is made with a
`menu=` of the one View menu, which pywebview builds as a MenuStrip (`StripViewMenu`).
An item says what was chosen (`choose`), and the app then runs one fixed expression in the
page (`view_script`), which has the receiver (`windowView` in app.js). It goes that way
round only: the page has no bridge to Python, so the menu cannot know what is shown and its
items carry no check marks. The app asks each page it has loaded what it holds (`PAGE_STATE`)
and the items follow (`follow`).

The menus are made before any page has loaded, in the system's language, and pywebview
cannot make them again, so each page load gives the items that are there their titles.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Collection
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
PASTE = "paste:"  # and of one in its Edit menu

# pywebview's other items on macOS: their actions, and its localization keys for them. Not
# the full-screen item: AppKit itself gives that one its title, as the menu opens.
ENGINE_ITEMS = {
    "orderFrontStandardAboutPanel:": "cocoa.menu.about",
    "hide:": "cocoa.menu.hide",
    "hideOtherApplications:": "cocoa.menu.hideOthers",
    "unhideAllApplications:": "cocoa.menu.showAll",
    "terminate:": "cocoa.menu.quit",
    "cut:": "cocoa.menu.cut",
    "copy:": "cocoa.menu.copy",
    PASTE: "cocoa.menu.paste",
    "selectAll:": "cocoa.menu.selectAll",
}


def engine_titles(s: Strings) -> dict[str, str]:
    """pywebview's own menus and items on macOS (its localization keys) in sci2audio's
    words, which are macOS's own but for View: that menu has the name of the page's button."""
    return {
        "cocoa.menu.about": s("app.menu_about"),
        "cocoa.menu.services": s("app.menu_services"),
        "cocoa.menu.hide": s("app.menu_hide"),
        "cocoa.menu.hideOthers": s("app.menu_hide_others"),
        "cocoa.menu.showAll": s("app.menu_show_all"),
        "cocoa.menu.quit": s("app.close_quit"),
        "cocoa.menu.edit": s("app.menu_edit"),
        "cocoa.menu.cut": s("app.menu_cut"),
        "cocoa.menu.copy": s("app.menu_copy"),
        "cocoa.menu.paste": s("app.menu_paste"),
        "cocoa.menu.selectAll": s("app.menu_select_all"),
        "cocoa.menu.view": s("listen.view"),
        "cocoa.menu.fullscreen": s("app.menu_full_screen"),
    }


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
        self.menu: Any = None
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
        self.items, self.menu = items, menu
        self._read_back()

    def follow(self, areas: bool, keys: bool) -> None:
        """A page has loaded: the area items are enabled where it has the areas, and show
        their keys where those act."""
        self.areas = areas
        for item, (_, _, key) in zip(self.items, ITEMS, strict=True):
            item.setKeyEquivalent_(key if areas and keys else "")

    def speak(self, s: Strings) -> None:
        """Title the items, and pywebview's own menus and items with them, in the language
        of `s`; what AppKit adds to the menus stays as it is."""
        for item, (_, key, _) in zip(self.items, ITEMS, strict=True):
            item.setTitle_(s(key))
        self._read_back()
        titles = engine_titles(s)
        services = self.appkit.NSApp.servicesMenu()
        for menu in self._menus():
            for item in menu.itemArray():
                action = str(item.action())
                if action in ENGINE_ITEMS:
                    item.setTitle_(titles[ENGINE_ITEMS[action]])
                elif services is not None and item.submenu() == services:
                    item.setTitle_(titles["cocoa.menu.services"])
                # the menu bar shows a menu's own title, not its item's
                if action == PASTE:
                    menu.setTitle_(titles["cocoa.menu.edit"])
                elif action == FULL_SCREEN:
                    menu.setTitle_(titles["cocoa.menu.view"])

    def _read_back(self) -> None:
        """The titles from the menu, not from `items`: the installers' smoke test is to see an
        item that is missing there or out of order (#2438)."""
        ours = [item for item in self.menu.itemArray() if str(item.action()) == "chooseView:"]
        self.titles = [str(item.title()) for item in ours]

    def _menus(self) -> list[Any]:
        entries = self.appkit.NSApp.mainMenu().itemArray()
        return [menu for entry in entries if (menu := entry.submenu()) is not None]

    def _view_menu(self) -> Any:
        """pywebview's View menu, known by its full-screen item: its title is in the
        system's or the interface's language."""
        for menu in self._menus():
            if any(str(item.action()) == FULL_SCREEN for item in menu.itemArray()):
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
        self.menu: Any = None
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
        self.menu = self._view_menu(form)
        entries = self.menu.DropDownItems
        found = {str(item.Text): item for item in entries if str(item.Text) in views}
        self.items = {views[title]: item for title, item in found.items()}
        self.follow(areas=False, keys=True)
        self._read_back(self.names.values())

    def follow(self, areas: bool, keys: bool) -> None:
        """A page has loaded: the area items are enabled where it has the areas. Their keys
        are text only (`ShortcutKeyDisplayString`, never `ShortcutKeys`), as the page acts on
        them itself, and go while the person has the keys switched off."""
        for view, _, key in ITEMS:
            item = self.items[view]
            item.Enabled = areas or view in EVERYWHERE
            item.ShortcutKeyDisplayString = key.upper() if keys else ""

    def speak(self, s: Strings) -> None:
        """Title the menu and its items in the language of `s`."""
        self.menu.Text = s("listen.view")
        for view, key, _ in ITEMS:
            self.items[view].Text = s(key)
        self._read_back([s(key) for _, key, _ in ITEMS])

    def _read_back(self, names: Collection[str]) -> None:
        """The titles from the menu, as `ViewMenu` reads them: the entries that bear one of
        `names`, so not the line before Settings."""
        texts = [str(item.Text) for item in self.menu.DropDownItems]
        self.titles = [text for text in texts if text in names]

    def _view_menu(self, form: Any) -> Any:
        for control in form.Controls:
            for entry in getattr(control, "Items", ()):  # only the menu bar has any
                if str(entry.Text) == self.title:
                    return entry
        raise LookupError("no View menu")
