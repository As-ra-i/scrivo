"""Cmd-Tab and the Dock while a Scrivo window is open.

Scrivo is a menu bar app, which macOS leaves out of both. Someone who leaves
setup or Settings for another app needs a way back to the window.
"""

import plistlib
from functools import lru_cache

from AppKit import (
    NSApp, NSApplicationActivationPolicyAccessory, NSApplicationActivationPolicyRegular,
    NSMenu, NSMenuItem,
)

from scrivo.locales import get_locale, t

_open = set()
_menu_locale = None

_EDIT = (("Undo", "undo:", "z"), ("Redo", "redo:", "Z"), None, ("Cut", "cut:", "x"),
         ("Copy", "copy:", "c"), ("Paste", "paste:", "v"), ("Select All", "selectAll:", "a"))


_TABLES = "/System/Library/Frameworks/AppKit.framework/Resources/%s.loctable"
_CODES = {"zh-Hans": "zh_CN", "zh-Hant": "zh_TW", "pt": "pt_BR"}


@lru_cache(maxsize=1)
def _words(locale):
    """macOS's own translations of the standard commands, in Scrivo's language.

    NSBundle would answer in English: the app declares no other localization.
    """
    words = {}
    for name in ("Undo", "Document", "InputManager", "MenuCommands"):
        try:
            with open(_TABLES % name, "rb") as f:
                words.update(plistlib.load(f).get(_CODES.get(locale, locale), {}))
        except (OSError, ValueError):
            pass
    return words


def _word(title):
    words = _words(get_locale())
    word = words.get(title) or words.get("&" + title)
    return word if isinstance(word, str) else title


def _menu():
    """A regular app owns the menu bar; its shortcuts come from these items."""
    bar = NSMenu.alloc().init()
    for title, items in (
            ("", ((t("menu.quit"), "terminate:", "q"),)),
            (_word("File"), ((_word("Close"), "performClose:", "w"),)),
            (_word("Edit"), tuple(i and (_word(i[0]), *i[1:]) for i in _EDIT))):
        item, menu = NSMenuItem.alloc().init(), NSMenu.alloc().initWithTitle_(title)
        for entry in items:
            if entry is None:
                menu.addItem_(NSMenuItem.separatorItem())
            else:
                menu.addItemWithTitle_action_keyEquivalent_(*entry)
        item.setSubmenu_(menu)
        bar.addItem_(item)
    return bar


def show(owner):
    """Call before ordering the window front. Safe to repeat."""
    global _menu_locale
    _open.add(id(owner))
    locale = get_locale()
    if NSApp.mainMenu() is None or _menu_locale != locale:
        NSApp.setMainMenu_(_menu())
        _menu_locale = locale
    NSApp.setActivationPolicy_(NSApplicationActivationPolicyRegular)


def hide(owner):
    """Leave Cmd-Tab once the last window has closed."""
    if id(owner) in _open:
        _open.discard(id(owner))
        if not _open:
            NSApp.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
