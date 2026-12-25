"""Session-only dictation history and macOS focus checks."""
from collections import deque
from dataclasses import dataclass
import os
import threading
import time

import ApplicationServices as AX
import objc
from AppKit import NSMenu, NSMenuItem, NSObject, NSWorkspace
import Quartz

from scrivo.clipboard import copy_text
from scrivo.locales import t
from scrivo.profiles import group_for
from scrivo.samples import secure_input


def _read(element, key):
    error, value = AX.AXUIElementCopyAttributeValue(element, key, None)
    return value if not error else None


_EDITORS = {"AXTextField", "AXTextArea", "AXComboBox", "AXSearchField"}


def _writable_editor(field, role):
    # Paseo's message body also exposes AXSelectedTextRange. Its radio buttons
    # even have writable values, so neither signal alone identifies an editor.
    if role not in _EDITORS or not _read(field, "AXFocused"):
        return False
    error, writable = AX.AXUIElementIsAttributeSettable(field, "AXValue", None)
    return not error and bool(writable)


@dataclass(frozen=True)
class Target:
    app: object
    window: object
    field: object
    selection: tuple | None
    role: str | None = None
    paseo: bool = False
    editable: bool = False
    bundle_id: str = ""
    number: int | None = None  # the front window as the window server sees it

    @property
    def accepts_input(self):
        return not self.paseo or (self.editable and self.role in _EDITORS and self.field is not None)

    def matches(self, current, *, explicit=False):
        if current is None or self.app != current.app:
            return False
        hidden = self.field is None and self.role == "AXApplication" and not self.paseo
        # An app that answers slowly names its window one time and not the next.
        if self.window != current.window and not (
                hidden and self.number is not None and self.number == current.number):
            return False
        if not self.accepts_input or not current.accepts_input:
            return False
        if hidden:
            # Chrome and apps built on it publish no focus until asked. The same
            # window is all there is to know, and holding every dictation there
            # would be worse. A field that has appeared since must be an editor.
            return current.field is None or current.role in _EDITORS
        if self.role != current.role or self.field != current.field:
            return False
        if self.selection is not None and current.selection is not None:
            return self.selection == current.selection
        # Some editors and terminal views never expose a selected range.
        # A known change of field, window or role still takes precedence.
        return explicit or self.role in _EDITORS


def _electron(app):
    """An app that publishes its fields on request. Editors for code react badly."""
    url = app.bundleURL()
    return (url is not None and group_for(str(app.bundleIdentifier() or "")) != "code"
            and os.path.isdir(os.path.join(
                str(url.path()), "Contents/Frameworks/Electron Framework.framework")))


def _utf16_len(text):
    return len(text.encode("utf-16-le")) // 2


def _front_window(pid):
    options = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    for win in Quartz.CGWindowListCopyWindowInfo(options, Quartz.kCGNullWindowID) or ():
        if win.get("kCGWindowOwnerPID") == pid and win.get("kCGWindowLayer") == 0:
            return win.get("kCGWindowNumber")
    return None


def _hit_editor(field, point):
    # Quartz mouse and AX hit-testing use the same screen coordinates.
    # Electron may return a wrapper instead of the text area at this point.
    position = _read(field, "AXPosition")
    size = _read(field, "AXSize")
    if position is not None and size is not None:
        pos_ok, origin = AX.AXValueGetValue(position, AX.kAXValueCGPointType, None)
        size_ok, extent = AX.AXValueGetValue(size, AX.kAXValueCGSizeType, None)
        if pos_ok and size_ok:
            x, y = origin
            width, height = extent
            if x <= point[0] < x + width and y <= point[1] < y + height:
                return True
    err, node = AX.AXUIElementCopyElementAtPosition(
        AX.AXUIElementCreateSystemWide(), point[0], point[1], None)
    if err:
        return False
    for _ in range(8):
        if node is None:
            break
        if node == field:
            return True
        node = _read(node, "AXParent")
    return False


def capture(*, prepare=False, click=None, require_editor=False):
    """Read identities and selection only. Never read the field's content."""
    try:
        front = NSWorkspace.sharedWorkspace().frontmostApplication()
        if front is None:
            return None
        pid = front.processIdentifier()
        bundle_id = str(front.bundleIdentifier() or "")
        paseo = bundle_id == "sh.paseo.desktop"
        app = AX.AXUIElementCreateApplication(pid)
        AX.AXUIElementSetMessagingTimeout(app, 0.2)
        if prepare and (paseo or _electron(front)) and not _read(app, "AXManualAccessibility"):
            # Electron populates its AX tree asynchronously after this request.
            AX.AXUIElementSetAttributeValue(app, "AXManualAccessibility", True)
        window = _front_window(pid) if paseo else None
        if window is None:
            window = _read(app, "AXFocusedWindow")
        if window is None:
            window = _front_window(pid)
        if window is None:
            return None
        field = _read(app, "AXFocusedUIElement")
        if field is None:
            field = _read(AX.AXUIElementCreateSystemWide(), "AXFocusedUIElement")
            if field is not None and AX.AXUIElementGetPid(field, None) != (0, pid):
                return None
        if field is None:
            if not paseo and secure_input():
                return None  # Possibly a password field in an app that hides it.
            return Target(pid, window, None, None, "AXApplication", paseo, bundle_id=bundle_id,
                          number=_front_window(pid))
        if (_read(field, "AXSubrole") == "AXSecureTextField"
                or _read(field, "AXProtectedContent") is True):
            return None
        role = _read(field, "AXRole")
        selection = None
        value = _read(field, "AXSelectedTextRange")
        if value is not None:
            ok, span = AX.AXValueGetValue(value, AX.kAXValueCFRangeType, None)
            if ok:
                selection = tuple(span)
        editable = (paseo or require_editor or click is not None) and _writable_editor(field, role)
        if require_editor and not editable:
            return None
        if click is not None and (not editable or not _hit_editor(field, click)):
            return None
        return Target(pid, window, field, selection, role, paseo, editable, bundle_id,
                      None if paseo else _front_window(pid))
    except Exception:
        return None


@dataclass
class PendingClick:
    origin: Target
    deadline: float
    sequence: int = 0
    clicked: Target | None = None
    text: str = ""

    def active(self):
        return time.monotonic() < self.deadline

    def accepts(self, current):
        same_window = (self.origin.window == current.window
                       or (self.origin.number is not None and self.origin.number == current.number)) if current is not None else False
        return (self.active() and current is not None and current.editable
                and current.role in _EDITORS and current.field is not None
                and self.origin.app == current.app and same_window
                and (current.selection is None or current.selection[1] == 0))


def _cleared_stale(target, current):
    """Chrome and Electron can report a pre-send caret for ~150 ms after clearing."""
    return (target is not None and current is not None
            and target.field is not None and current.field == target.field
            and target.app == current.app and target.window == current.window
            and target.role == current.role
            and target.selection is not None and target.selection[0] > 0 and target.selection[1] == 0
            and current.selection == (0, 0)
            and _read(current.field, "AXNumberOfCharacters") == 0)


class RecordingFocus:
    """Lock onto the first editor in the original Paseo window during recording."""

    def __init__(self):
        self._stop = threading.Event()
        self._ready = threading.Event()
        self.origin = None
        self.target = None
        self.needs_focus = False

    def start(self):
        threading.Thread(target=self._watch, daemon=True).start()

    def stop(self):
        self._stop.set()

    def result(self):
        if self._ready.wait(0.2) and not self.needs_focus:
            return self.target
        return None

    def _observe(self, current):
        if (self.target is None and current is not None and current.accepts_input
                and current.app == self.origin.app and current.window == self.origin.window):
            self.target = current
        elif _cleared_stale(self.target, current):
            self.target = current
        self.needs_focus = self.target is None or not self.target.matches(current)

    def _watch(self):
        try:
            self.origin = capture(prepare=True)
            if self.origin is None or not self.origin.paseo:
                self.target = self.origin
                self._ready.set()
                self._settle_non_paseo()
                return
            self._observe(self.origin)
            while not self._stop.wait(0.25):
                with objc.autorelease_pool():
                    current = capture()
                    if not self._stop.is_set():
                        self._observe(current)
        finally:
            self._ready.set()

    def _settle_non_paseo(self):
        """Pick up an async Electron editor or a cleared pre-send caret."""
        target = self.target
        if target is None:
            return
        hidden = target.field is None and target.role == "AXApplication"
        stale_caret = (target.field is not None and target.selection is not None
                       and target.selection[0] > 0 and target.selection[1] == 0)
        if not hidden and not stale_caret:
            return
        if self._stop.wait(0.18):
            return
        with objc.autorelease_pool():
            current = capture()
        if current is None or self._stop.is_set() or current.app != target.app:
            return
        same_window = (current.window == target.window
                       or (target.number is not None and target.number == current.number))
        if hidden and same_window and current.field is not None and current.role in _EDITORS:
            self.target = current
        elif _cleared_stale(target, current):
            self.target = current


class RecentMenu(NSObject):
    def initWithMenu_(self, menu):
        self = objc.super(RecentMenu, self).init()
        self.entries = deque(maxlen=10)
        self.on_clear = None
        self.on_copy = None
        self.sub = NSMenu.alloc().init()
        self.sub.setDelegate_(self)
        title = t("menu.recent.title")
        item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, None, "")
        item.setSubmenu_(self.sub)
        index = menu.indexOfItemWithTarget_andAction_(menu.delegate(), "openSettings:")
        menu.insertItem_atIndex_(item, max(0, index))
        return self

    def menuNeedsUpdate_(self, menu):
        menu.removeAllItems()
        note = t("menu.recent.select_to_copy") if self.entries else t("menu.recent.empty")
        menu.addItemWithTitle_action_keyEquivalent_(note, None, "")
        for text in self.entries.copy():
            line = " ".join(text.split())
            item = menu.addItemWithTitle_action_keyEquivalent_(
                line[:36] + ("…" if len(line) > 36 else ""), "copyEntry:", "")
            item.setRepresentedObject_(text)
            item.setTarget_(self)
        if self.entries:
            menu.addItem_(NSMenuItem.separatorItem())
            clear = menu.addItemWithTitle_action_keyEquivalent_(
                t("menu.recent.clear"), "clearEntries:", "")
            clear.setTarget_(self)

    def copyEntry_(self, sender):
        if self.on_copy:
            self.on_copy()
        copy_text(str(sender.representedObject()))

    def clearEntries_(self, sender):
        self.entries.clear()
        self.sub.removeAllItems()
        if self.on_clear:
            self.on_clear()
