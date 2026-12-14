"""Session-only dictation history and macOS focus checks."""
from collections import deque
from dataclasses import dataclass
import threading
import time

import ApplicationServices as AX
import objc
from AppKit import NSMenu, NSMenuItem, NSObject, NSWorkspace
import Quartz

from scrivo.clipboard import copy_text
from scrivo.locales import get_locale


def wording(ko, en):
    return ko if get_locale() == "ko" else en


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

    @property
    def accepts_input(self):
        return not self.paseo or (self.editable and self.role in _EDITORS and self.field is not None)

    def matches(self, current, *, explicit=False):
        if current is None or self.app != current.app or self.window != current.window:
            return False
        if not self.accepts_input or not current.accepts_input:
            return False
        if self.role != current.role or self.field != current.field:
            return False
        if self.selection is not None and current.selection is not None:
            return self.selection == current.selection
        # Some editors and terminal views never expose a selected range.
        # A known change of field, window or role still takes precedence.
        return explicit or self.role in _EDITORS


def _utf16_len(text):
    return len(text.encode("utf-16-le")) // 2


def select_for_retract(target, text):
    """Select ``text`` right before the caret, if it is still the dictation.

    Retracting is only safe when the field the dictation went into is still
    focused, nothing is selected, and the characters just before the caret are
    exactly the pasted text. Only that span is read, never the rest of the
    field. Returns True once the span is selected; the caller then deletes it.
    """
    if target is None or target.field is None or not text:
        return False
    current = capture()
    if current is None or current.field is None:
        return False
    if current.app != target.app or current.window != target.window or current.field != target.field:
        return False
    if current.selection is None or current.selection[1] != 0:
        return False
    length = _utf16_len(text)
    start = current.selection[0] - length
    if start < 0:
        return False
    span = AX.AXValueCreate(AX.kAXValueCFRangeType, (start, length))
    error, before = AX.AXUIElementCopyParameterizedAttributeValue(
        current.field, "AXStringForRange", span, None)
    if error or before is None or str(before) != text:
        return False
    if AX.AXUIElementSetAttributeValue(current.field, "AXSelectedTextRange", span):
        return False
    value = _read(current.field, "AXSelectedTextRange")
    ok, selected = AX.AXValueGetValue(value, AX.kAXValueCFRangeType, None) if value is not None else (False, None)
    return bool(ok) and tuple(selected) == (start, length)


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
        paseo = front.bundleIdentifier() == "sh.paseo.desktop"
        app = AX.AXUIElementCreateApplication(pid)
        AX.AXUIElementSetMessagingTimeout(app, 0.2)
        if paseo and prepare and not _read(app, "AXManualAccessibility"):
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
            return Target(pid, window, None, None, "AXApplication", paseo)
        if _read(field, "AXSubrole") == "AXSecureTextField":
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
        return Target(pid, window, field, selection, role, paseo, editable)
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
        return (self.active() and current is not None and current.editable
                and current.role in _EDITORS and current.field is not None
                and self.origin.app == current.app and self.origin.window == current.window
                and (current.selection is None or current.selection[1] == 0))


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
        self.needs_focus = self.target is None or not self.target.matches(current)

    def _watch(self):
        try:
            self.origin = capture(prepare=True)
            if self.origin is None or not self.origin.paseo:
                self.target = self.origin
                return
            self._observe(self.origin)
            while not self._stop.wait(0.25):
                with objc.autorelease_pool():
                    current = capture()
                    if not self._stop.is_set():
                        self._observe(current)
        finally:
            self._ready.set()


class RecentMenu(NSObject):
    def initWithMenu_(self, menu):
        self = objc.super(RecentMenu, self).init()
        self.entries = deque(maxlen=10)
        self.on_clear = None
        self.on_copy = None
        self.sub = NSMenu.alloc().init()
        self.sub.setDelegate_(self)
        title = wording("최근 전사", "Recent dictations")
        item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, None, "")
        item.setSubmenu_(self.sub)
        index = menu.indexOfItemWithTarget_andAction_(menu.delegate(), "openSettings:")
        menu.insertItem_atIndex_(item, max(0, index))
        return self

    def menuNeedsUpdate_(self, menu):
        menu.removeAllItems()
        note = wording("선택하면 복사됩니다", "Select to copy") if self.entries else wording(
            "최근 전사가 없습니다", "No dictations yet")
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
                wording("기록 비우기", "Clear history"), "clearEntries:", "")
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
