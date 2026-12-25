"""Bounded Accessibility operations for the most recently delivered dictation.

No keyboard observation and no AXValue fallback. A change of app, window, field,
secure-input status or an unprovable range ends the operation.
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass

import ApplicationServices as AX
import objc
from CoreFoundation import (
    CFRunLoopAddSource, CFRunLoopGetCurrent, CFRunLoopRemoveSource,
    CFRunLoopRunInMode, kCFRunLoopDefaultMode,
)

from scrivo.dictionary import detect_corrections
from scrivo.recovery import _read, _utf16_len, capture

_TIMEOUT = 60.
_SETTLED = 2.5   # an edit left alone this long is finished
_SEEN = .2       # when the text is sent or left, a shorter pause is enough
_MAX_UNITS = 4096
_SECRET_APPS = ("com.1password.", "com.agilebits.", "com.apple.keychainaccess",
                "com.apple.passwords", "com.bitwarden.", "com.lastpass.", "com.keepass")
_PRIVATE = re.compile(
    r"\d{5}|(?:password|passcode|token|secret|api.?key|비밀번호|인증번호|계좌|카드번호)"
    r"|(?=[a-zA-Z0-9_-]{18,}$)(?=.*[0-9])(?=.*[a-zA-Z])",
    re.IGNORECASE,
)


def eligible(target):
    return (target is not None and target.field is not None and target.selection is not None
            and target.role in ("AXTextField", "AXTextArea", "AXComboBox")
            and not target.bundle_id.lower().startswith(_SECRET_APPS))


def _same(target, current):
    return (eligible(target) and eligible(current) and target.app == current.app
            and target.window == current.window and target.field == current.field
            and target.role == current.role)


def _range(start, length):
    return AX.AXValueCreate(AX.kAXValueCFRangeType, (start, length))


def _read_range(field, start, length):
    if start < 0 or length <= 0:
        return None
    error, content = AX.AXUIElementCopyParameterizedAttributeValue(
        field, "AXStringForRange", _range(start, length), None)
    if error or content is None or _utf16_len(str(content)) != length:
        return None
    return str(content)


@dataclass(frozen=True)
class PasteSpan:
    target: object
    text: str
    length: int
    total: int

    @classmethod
    def verify(cls, target, text):
        """Establish the anchor after Cmd-V has actually reached the editor."""
        if not eligible(target) or not text or not 1 <= _utf16_len(text) <= _MAX_UNITS:
            return None
        start, size = target.selection[0], _utf16_len(text)
        now = capture()
        if not _same(target, now) or now.selection != (start + size, 0):
            return None
        count = _read(now.field, "AXNumberOfCharacters")
        # Only a paste at the end has a provable right edge. In the middle of
        # a document a length delta could otherwise include unrelated text.
        if not isinstance(count, int) or count != start + size:
            return None
        if _read_range(now.field, start, size) != text:
            return None
        return cls(target, text, size, count)

    def snapshot(self):
        """Use the editor's length delta. Never ask for surrounding text."""
        now = capture()
        if not _same(self.target, now):
            return None
        start = self.target.selection[0]
        count = _read(now.field, "AXNumberOfCharacters")
        if not isinstance(count, int) or abs(count - self.total) > 48:
            return None
        size = self.length + count - self.total
        pos, selected = now.selection
        if not 0 <= size <= _MAX_UNITS or pos < start or pos + selected > start + size:
            return None
        if size == 0:
            return None  # Sent or cleared. What came before was the finished text.
        if selected:
            return ""  # A selection is not an edit.
        value = _read_range(now.field, start, size)
        if value is None or (value != self.text and value.startswith(self.text)):
            return None  # Appended prose, not a correction.
        return value


class CorrectionWatch:
    """At most one short-lived worker, scoped to one verified paste. Off in Settings stops it."""
    def __init__(self):
        self._stop = None
        self._lock = threading.Lock()

    def cancel(self):
        with self._lock:
            if self._stop is not None:
                self._stop.set()
                self._stop = None

    def start(self, target, text, on_edit):
        self.cancel()
        if not eligible(target) or not text or _utf16_len(text) > _MAX_UNITS or _PRIVATE.search(text):
            return
        stop = threading.Event()
        with self._lock:
            self._stop = stop
        threading.Thread(target=self._run, args=(stop, target, text, on_edit), daemon=True,
                         name="Scrivo correction").start()

    @staticmethod
    def _run(stop, target, text, on_edit):
        try:
            with objc.autorelease_pool():
                for delay in (.04, .06, .1, .15, .2):
                    if stop.wait(delay):
                        return
                    span = PasteSpan.verify(target, text)
                    if span is not None:
                        break
                else:
                    return
                CorrectionWatch._observe(stop, span, on_edit)
        except Exception:
            # Incompatible editors simply do not learn. No editor data in logs.
            return

    @staticmethod
    def _observe(stop, span, on_edit):
        deadline = time.monotonic() + _TIMEOUT
        changed = threading.Event()
        def notified(observer, element, notification, context):
            changed.set()

        target = span.target
        loop = CFRunLoopGetCurrent()
        source = None
        try:
            # An observer keeps idle cost low. Editors unable to publish changes
            # can still learn if they support exact, bounded range reads.
            try:
                error, observer = AX.AXObserverCreate(target.app, notified, None)
                if not error and not AX.AXObserverAddNotification(
                        observer, target.field, "AXValueChanged", None):
                    source = AX.AXObserverGetRunLoopSource(observer)
                    CFRunLoopAddSource(loop, source, kCFRunLoopDefaultMode)
            except Exception:
                source = None
            candidate = None
            since = seen = 0.
            base = span.text

            def report():
                nonlocal base
                # Compare with what was already reported, so each fix counts once.
                if candidate != base and detect_corrections(base, candidate):
                    on_edit(base, candidate)
                    base = candidate

            started = time.monotonic()
            next_check = started + .15
            ended = 0.
            while time.monotonic() < deadline:
                if stop.is_set():
                    ended = time.monotonic()
                    break
                if source is not None:
                    CFRunLoopRunInMode(kCFRunLoopDefaultMode, .1, True)
                elif stop.wait(.15):
                    ended = time.monotonic()
                    break
                now = time.monotonic()
                if stop.is_set():
                    ended = now
                    break
                if now >= deadline:
                    break
                if now < next_check and not changed.is_set():
                    continue
                notified_now = changed.is_set()
                changed.clear()
                # Chrome and Electron accept AXObserver without always delivering
                # notifications. Poll briskly early on so quick chat fixes are caught.
                if candidate or notified_now or source is None:
                    next_check = now + .12
                else:
                    next_check = now + (.15 if now - started < 15. else .4)
                # Poll identities and range only while the original field is focused.
                with objc.autorelease_pool():
                    value = span.snapshot()
                if value is None or stop.is_set():
                    ended = now
                    break
                if not value:
                    continue
                if value == span.text:
                    candidate = None
                elif value != candidate:
                    candidate, since = value, now
                elif now - since >= _SETTLED:
                    report()
                seen = now
            # Sent, left, timed out or dictating again: the last text that stood
            # still counts. Never read the field again here.
            if candidate and max(seen, ended) - since >= _SEEN:
                report()
        finally:
            if source is not None:
                CFRunLoopRemoveSource(loop, source, kCFRunLoopDefaultMode)
                AX.AXObserverRemoveNotification(observer, target.field, "AXValueChanged")
