"""Tests for shortcut formatting and active-shortcut selection."""

import types
import unittest
from unittest.mock import MagicMock, patch

from AppKit import NSDragOperationCopy, NSMakeRect
from Quartz import (
    kCGEventFlagMaskAlternate,
    kCGEventFlagMaskShift,
    kCGEventFlagMaskCommand,
)

from scrivo.widgets import (
    AppBundleDragView,
    active_shortcut,
    format_shortcut,
    packaged_app_bundle_path,
)


class TestFormatShortcut(unittest.TestCase):
    def setUp(self):
        # Modifier-only labels ("Right ⌘") are localized; pin English.
        from scrivo.locales import set_locale
        set_locale("en")

    def test_regular_chord(self):
        self.assertEqual(format_shortcut(0x31, int(kCGEventFlagMaskAlternate)), "⌥Space")

    def test_regular_chord_multiple_modifiers(self):
        mods = int(kCGEventFlagMaskAlternate | kCGEventFlagMaskShift)
        self.assertEqual(format_shortcut(0x06, mods), "⌥⇧Z")

    def test_modifier_only_right_command(self):
        self.assertEqual(format_shortcut(0x36, 0), "Right ⌘")

    def test_modifier_only_left_command(self):
        self.assertEqual(format_shortcut(0x37, 0), "Left ⌘")

    def test_modifier_only_right_option(self):
        self.assertEqual(format_shortcut(0x3D, 0), "Right ⌥")

    def test_modifier_only_fn(self):
        self.assertEqual(format_shortcut(0x3F, 0), "fn")

    def test_unknown_keycode_falls_back_to_hex(self):
        self.assertEqual(format_shortcut(0x7A, 0), "0x7A")


class TestActiveShortcut(unittest.TestCase):
    def _prefs(self, mode):
        return types.SimpleNamespace(
            recording_mode=mode,
            hotkey_keycode=0x31,
            hotkey_modifiers=int(kCGEventFlagMaskAlternate),
            ptt_hotkey_keycode=0x36,
            ptt_hotkey_modifiers=0,
        )

    def test_toggle_mode_uses_main_hotkey(self):
        self.assertEqual(
            active_shortcut(self._prefs("toggle")),
            (0x31, int(kCGEventFlagMaskAlternate)),
        )

    def test_hold_mode_uses_ptt_hotkey(self):
        self.assertEqual(active_shortcut(self._prefs("hold")), (0x36, 0))


class TestPackagedAppBundlePath(unittest.TestCase):
    @patch("scrivo.widgets.NSBundle")
    def test_returns_packaged_app_path(self, mock_bundle_class):
        bundle = MagicMock()
        bundle.bundlePath.return_value = "/Applications/scrivo.app"
        mock_bundle_class.mainBundle.return_value = bundle

        self.assertEqual(packaged_app_bundle_path(), "/Applications/scrivo.app")

    @patch("scrivo.widgets.NSBundle")
    def test_returns_none_for_source_interpreter(self, mock_bundle_class):
        bundle = MagicMock()
        bundle.bundlePath.return_value = "/usr/local/bin"
        mock_bundle_class.mainBundle.return_value = bundle

        self.assertIsNone(packaged_app_bundle_path())


class TestAppBundleDragView(unittest.TestCase):
    def test_offers_copy_drag_operation(self):
        view = AppBundleDragView.alloc().init()

        self.assertEqual(
            view.draggingSession_sourceOperationMaskForDraggingContext_(None, 0),
            NSDragOperationCopy,
        )

    def test_icon_hint_and_grip_share_vertical_center(self):
        view = (
            AppBundleDragView.alloc()
            .initWithFrame_bundlePath_accessibilityLabel_(
                NSMakeRect(0, 0, 396, 44),
                "/Applications/scrivo.app",
                "Drag this item into the Accessibility list.",
            )
        )

        centers = [
            subview.frame().origin.y + subview.frame().size.height / 2.0
            for subview in view.subviews()
        ]
        self.assertEqual(len(centers), 3)
        for center in centers:
            self.assertAlmostEqual(center, 22.0)


if __name__ == "__main__":
    unittest.main()


class TestShortcutFieldKeycap(unittest.TestCase):
    """Click-to-record keycap behaviour (no separate Change button)."""

    def setUp(self):
        from scrivo.locales import set_locale
        set_locale("en")
        from scrivo.widgets import ShortcutField
        self.prefs = types.SimpleNamespace(hotkey_keycode=0x31, hotkey_modifiers=int(kCGEventFlagMaskAlternate))
        self.field = ShortcutField.alloc().initWithFrame_preferences_(
            NSMakeRect(0, 0, 100, 24), self.prefs
        )
        # No window offscreen: makeFirstResponder_ is a no-op stand-in.
        self.field.window = MagicMock()

    def _key(self, keycode, flags=0):
        event = MagicMock()
        event.keyCode.return_value = keycode
        event.modifierFlags.return_value = flags
        return event

    def test_click_starts_capture_and_prompt(self):
        self.field.mouseDown_(None)
        self.assertTrue(self.field._capturing)
        self.assertEqual(self.field.stringValue(), "Type Shortcut")

    def test_escape_cancels_and_restores_label(self):
        self.field.mouseDown_(None)
        self.field.keyDown_(self._key(0x35))
        self.assertFalse(self.field._capturing)
        self.assertEqual(self.field.stringValue(), "⌥Space")

    def test_chord_is_saved(self):
        from AppKit import NSEventModifierFlagCommand, NSEventModifierFlagShift
        changed = MagicMock()
        self.field._on_change = changed
        self.field.mouseDown_(None)
        self.field.keyDown_(self._key(0x06, NSEventModifierFlagCommand | NSEventModifierFlagShift))
        self.assertEqual(self.prefs.hotkey_keycode, 0x06)
        self.assertEqual(self.prefs.hotkey_modifiers, int(kCGEventFlagMaskShift | kCGEventFlagMaskCommand))
        self.assertEqual(self.field.stringValue(), "⇧⌘Z")
        changed.assert_called_once()

    def test_disabled_field_ignores_click(self):
        self.field.setEnabled_(False)
        self.field.mouseDown_(None)
        self.assertFalse(self.field._capturing)

    def test_disabling_mid_capture_cancels(self):
        self.field.mouseDown_(None)
        self.field.setEnabled_(False)
        self.assertFalse(self.field._capturing)
        self.assertEqual(self.field.stringValue(), "⌥Space")

    def test_return_on_focused_keycap_starts_capture(self):
        self.field.keyDown_(self._key(0x24))
        self.assertTrue(self.field._capturing)
