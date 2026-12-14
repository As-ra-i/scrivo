"""Clipboard swap pattern: backup, write, paste, restore."""

import threading
import time
from AppKit import NSPasteboard, NSPasteboardItem, NSData, NSPasteboardTypeString
from Quartz import (
    CGEventSourceCreate,
    CGEventCreateKeyboardEvent,
    CGEventSetFlags,
    CGEventPost,
    kCGEventSourceStateHIDSystemState,
    kCGEventFlagMaskCommand,
    kCGHIDEventTap,
)

from scrivo.preferences import CLIPBOARD_RESTORE_DELAY

# One clipboard swap at a time: a second paste must not start while the first
# is still waiting to put the user's clipboard back.
_swap_lock = threading.Lock()

kVK_ANSI_V = 0x09
kVK_Delete = 0x33


def backup() -> list:
    """Back up all clipboard items (preserves images, rich text, etc.)."""
    pb = NSPasteboard.generalPasteboard()
    items = pb.pasteboardItems()
    if not items:
        return []

    saved = []
    for item in items:
        item_data = {}
        for ptype in item.types():
            data = item.dataForType_(ptype)
            if data is not None:
                item_data[ptype] = NSData.dataWithData_(data)
        saved.append(item_data)
    return saved


def restore(saved: list):
    """Restore clipboard contents from a backup."""
    pb = NSPasteboard.generalPasteboard()
    pb.clearContents()
    if not saved:
        return

    new_items = []
    for item_data in saved:
        pb_item = NSPasteboardItem.alloc().init()
        for ptype, data in item_data.items():
            pb_item.setData_forType_(data, ptype)
        new_items.append(pb_item)
    pb.writeObjects_(new_items)


def _set_text(text: str):
    pb = NSPasteboard.generalPasteboard()
    pb.clearContents()
    pb.setString_forType_(text, NSPasteboardTypeString)


def _post_keypress(keycode: int, flags: int = 0):
    source = CGEventSourceCreate(kCGEventSourceStateHIDSystemState)
    down = CGEventCreateKeyboardEvent(source, keycode, True)
    up = CGEventCreateKeyboardEvent(source, keycode, False)
    CGEventSetFlags(down, flags)
    CGEventSetFlags(up, flags)
    CGEventPost(kCGHIDEventTap, down)
    CGEventPost(kCGHIDEventTap, up)


def _simulate_cmd_v():
    _post_keypress(kVK_ANSI_V, kCGEventFlagMaskCommand)


def _simulate_delete_backward(repeat_count: int):
    for _ in range(max(0, repeat_count)):
        _post_keypress(kVK_Delete)


def copy_text(text):
    with _swap_lock:
        _set_text(text)


def paste_and_restore(text: str, after_paste=None, guard=None):
    """Write text to clipboard, paste via Cmd-V, then restore original clipboard.

    `after_paste` runs as soon as the keystroke is posted. The text is on its
    way into the app at that point; what remains is waiting for the app to
    read the clipboard before the old contents go back, which the user does
    not need to sit through.
    """
    with _swap_lock:
        saved = backup()
        ours = None
        try:
            _set_text(text)
            ours = NSPasteboard.generalPasteboard().changeCount()
            time.sleep(0.05)
            if NSPasteboard.generalPasteboard().changeCount() != ours:
                # Something else wrote the clipboard: Cmd-V would paste that.
                return False
            if guard is not None and not guard():
                return False
            _simulate_cmd_v()
            if after_paste is not None:
                try:
                    after_paste()
                except Exception:
                    pass
            time.sleep(CLIPBOARD_RESTORE_DELAY)
            return True
        finally:
            # Only put the old clipboard back if nobody copied in the meantime;
            # otherwise the user's fresh copy would be silently overwritten.
            if ours is None or NSPasteboard.generalPasteboard().changeCount() == ours:
                restore(saved)


def delete_selection():
    """Delete the current selection with a single Delete keypress."""
    _simulate_delete_backward(1)
