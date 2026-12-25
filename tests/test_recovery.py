import unittest
from unittest.mock import patch

from AppKit import NSApplication, NSMenu
from scrivo.recovery import PendingClick, RecentMenu, RecordingFocus, Target, capture


class RecoveryTests(unittest.TestCase):
    def test_click_in_editor_with_wrapper_hit(self):
        from scrivo.recovery import _hit_editor
        with (patch("scrivo.recovery._read", return_value=object()),
              patch("scrivo.recovery.AX.AXValueGetValue",
                    side_effect=[(True, (120, 200)), (True, (300, 50))] * 2),
              patch("scrivo.recovery.AX.AXUIElementCopyElementAtPosition",
                    return_value=(1, None))):
            self.assertTrue(_hit_editor(3, (134, 220)))
            self.assertFalse(_hit_editor(3, (134, 190)))

    def test_click_before_transcription_waits_for_focus(self):
        from threading import Lock
        from unittest.mock import Mock
        from scrivo.main import AppDelegate
        target = Target(1, 2, 3, (0, 0), "AXTextArea", True, True)
        pending = PendingClick(Target(1, 2, None, None), float("inf"))
        app = Mock(_pending=pending, _lock=Lock())
        with (patch("scrivo.main.threading.Timer") as timer,
              patch("scrivo.main.time.sleep"),
              patch("scrivo.main.capture", side_effect=[None, None, target])):
            AppDelegate.inputClicked(app, pending, (10, 20))
            timer.call_args.args[1]()
            self.assertIs(pending.clicked, target)
            app._paste_clicked.assert_not_called()

    def test_click_window_deadline_and_selection(self):
        origin = Target(1, 2, None, None, "AXApplication", True, number=42)
        pending = PendingClick(origin, 130)
        editor = Target(1, 2, 3, (0, 0), "AXTextArea", True, True, number=42)
        by_number = Target(1, "ax-win", 3, (0, 0), "AXTextArea", False, True, number=42)
        with patch("scrivo.recovery.time.monotonic", return_value=129.9) as clock:
            self.assertTrue(pending.accepts(editor))
            self.assertTrue(pending.accepts(by_number))
            for other in [None, origin, Target(1, 2, 3, (0, 2), "AXTextArea", True, True),
                          Target(1, 4, 3, None, "AXTextArea", True, True, number=99),
                          Target(4, 2, 3, None, "AXTextArea", True, True, number=42)]:
                self.assertFalse(pending.accepts(other))
            clock.return_value = 130
            self.assertFalse(pending.accepts(editor))

    def test_recording_focus_settles_stale_presend_caret_and_electron_editor(self):
        stale = Target(1, 2, "F", (5, 0), "AXTextArea", number=2)
        cleared = Target(1, 2, "F", (0, 0), "AXTextArea", number=2)
        focus = RecordingFocus()
        with (patch("scrivo.recovery.capture", side_effect=[stale, cleared]),
              patch("scrivo.recovery._read", return_value=0),
              patch.object(focus._stop, "wait", return_value=False)):
            focus._watch()
        self.assertEqual(focus.result(), cleared)

        # Real caret move inside non-empty text is NOT treated as cleared.
        focus2 = RecordingFocus()
        with (patch("scrivo.recovery.capture", side_effect=[stale, cleared]),
              patch("scrivo.recovery._read", return_value=5),
              patch.object(focus2._stop, "wait", return_value=False)):
            focus2._watch()
        self.assertEqual(focus2.result(), stale)

        # Electron app populating its AX tree asynchronously upgrades hidden target.
        hidden = Target(1, 2, None, None, "AXApplication", number=2)
        focus3 = RecordingFocus()
        with (patch("scrivo.recovery.capture", side_effect=[hidden, cleared]),
              patch.object(focus3._stop, "wait", return_value=False)):
            focus3._watch()
        self.assertEqual(focus3.result(), cleared)

    def test_click_guard_rechecks_before_paste(self):
        from threading import Lock
        from unittest.mock import Mock
        from scrivo.main import AppDelegate
        target = Target(1, 2, 3, (0, 0), "AXTextArea", True, True)
        pending = PendingClick(target, float("inf"), clicked=target, text="held")
        app = Mock(_pending=pending, _lock=Lock(), _busy=False, _recording=False)
        with (patch("scrivo.main.timing_log.append"),
              patch("scrivo.main.permissions.can_control", return_value=True),
              patch("scrivo.main.capture", side_effect=[target, None, target, target]),
              patch("scrivo.main.paste_and_restore", side_effect=lambda text, guard: guard()) as paste):
            AppDelegate._paste_clicked(app, pending, 0)
            self.assertFalse(app._busy)
            app.performSelectorOnMainThread_withObject_waitUntilDone_.assert_not_called()
            AppDelegate._paste_clicked(app, pending, 0)
            AppDelegate._paste_clicked(app, pending, 0)
            self.assertEqual(paste.call_count, 2)
            app.performSelectorOnMainThread_withObject_waitUntilDone_.assert_called_once()

    def test_capture_paseo_window_and_secure_field(self):
        with (patch("scrivo.recovery.NSWorkspace") as workspace,
              patch("scrivo.recovery._front_window", return_value=42) as window,
              patch("scrivo.recovery._read", return_value=None) as read):
            app = workspace.sharedWorkspace.return_value.frontmostApplication.return_value
            app.processIdentifier.return_value = 123
            app.bundleIdentifier.return_value = "sh.paseo.desktop"
            start = capture()
            self.assertIsNotNone(start)
            self.assertFalse(start.matches(capture()))
            window.return_value = 43
            self.assertFalse(start.matches(capture()))
            read.side_effect = lambda element, key: {
                "AXFocusedUIElement": 3, "AXSubrole": "AXSecureTextField"
            }.get(key)
            self.assertIsNone(capture())

    def test_unknown_focus_and_electron_apps(self):
        import tempfile
        from pathlib import Path
        with (tempfile.TemporaryDirectory() as folder,
              patch("scrivo.recovery.NSWorkspace") as workspace,
              patch("scrivo.recovery._front_window", return_value=42),
              patch("scrivo.recovery._read", return_value=None),
              patch("scrivo.recovery.secure_input", return_value=False) as secure,
              patch("scrivo.recovery.AX.AXUIElementSetAttributeValue") as enable):
            app = workspace.sharedWorkspace.return_value.frontmostApplication.return_value
            app.processIdentifier.return_value = 123
            app.bundleURL.return_value.path.return_value = folder
            app.bundleIdentifier.return_value = "com.anthropic.claudefordesktop"
            self.assertTrue(capture(prepare=True).matches(capture()))
            enable.assert_not_called()
            Path(folder, "Contents/Frameworks/Electron Framework.framework").mkdir(parents=True)
            capture(prepare=True)
            enable.assert_called_once()
            app.bundleIdentifier.return_value = "com.microsoft.VSCode"
            capture(prepare=True)
            enable.assert_called_once()
            secure.return_value = True
            self.assertIsNone(capture())

    def test_paseo_never_pastes_to_the_window_alone(self):
        for field, role in [(None, "AXApplication"), (3, "AXGroup"), (3, "AXWebArea")]:
            start = Target(1, 2, field, None, role, True)
            self.assertFalse(start.matches(start))
            self.assertFalse(start.matches(Target(1, 4, field, None, role, True)))
            self.assertFalse(start.matches(Target(1, 2, 5, None, role, True)))
            other = Target(1, 2, field, None, role)
            # No focus information at all is how Chrome looks. An element that
            # is known not to be an editor still never gets a paste.
            self.assertEqual(other.matches(other), field is None)
            self.assertFalse(other.matches(Target(1, 4, field, None, role)))
            self.assertFalse(other.matches(Target(5, 2, field, None, role)))
        hidden = Target(1, 2, None, None, "AXApplication")
        self.assertTrue(hidden.matches(Target(1, 2, 3, (0, 0), "AXTextArea")))
        slow = Target(1, 42, None, None, "AXApplication", number=42)
        self.assertTrue(slow.matches(Target(1, "window", None, None, "AXApplication", number=42)))
        self.assertFalse(slow.matches(Target(1, "window", None, None, "AXApplication", number=43)))
        self.assertFalse(hidden.matches(Target(1, 2, 3, None, "AXButton")))
        button = Target(1, 2, 3, None, "AXButton", True)
        self.assertFalse(button.matches(button))
        editor = Target(1, 2, 3, None, "AXTextArea")
        self.assertTrue(editor.matches(editor))
        cursor = Target(1, 2, 3, (1, 0), "AXTextArea", True, True)
        self.assertTrue(cursor.matches(cursor))
        self.assertFalse(cursor.matches(Target(1, 2, 3, (2, 0), "AXTextArea", True, True)))

    def test_paseo_click_trace_including_non_editors_with_ranges(self):
        with (patch("scrivo.recovery.NSWorkspace") as workspace,
              patch("scrivo.recovery._front_window", return_value=42),
              patch("scrivo.recovery._read") as read,
              patch("scrivo.recovery.AX.AXUIElementSetAttributeValue") as enable,
              patch("scrivo.recovery.AX.AXUIElementIsAttributeSettable") as can_set,
              patch("scrivo.recovery.AX.AXValueGetValue", return_value=(True, (0, 0)))):
            app = workspace.sharedWorkspace.return_value.frontmostApplication.return_value
            app.processIdentifier.return_value = 123
            app.bundleIdentifier.return_value = "sh.paseo.desktop"
            for role, focus, writable, expected in [
                ("AXTextArea", True, True, True), ("AXGroup", True, False, False),
                ("AXTextArea", True, True, True), ("AXRadioButton", True, True, False),
                ("AXButton", True, False, False), ("AXWebArea", True, False, False),
                ("AXTextArea", False, True, False), ("AXTextArea", True, False, False),
            ]:
                read.side_effect = lambda element, key: {
                    "AXFocusedUIElement": 3, "AXFocused": focus,
                    "AXSelectedTextRange": 1, "AXRole": role
                }.get(key)
                can_set.return_value = 0, writable
                target = capture(prepare=not enable.called)
                self.assertEqual(target.selection, (0, 0))
                self.assertEqual(target.matches(capture()), expected, role)
                self.assertEqual(target.matches(capture(), explicit=True), expected, role)
            self.assertEqual(enable.call_count, 1)
            self.assertEqual(enable.call_args.args[1:], ("AXManualAccessibility", True))

    def test_recording_can_acquire_first_input_only_in_original_window(self):
        focus = RecordingFocus()
        focus.origin = Target(1, 2, 3, (0, 0), "AXGroup", True)
        focus._observe(focus.origin)
        self.assertTrue(focus.needs_focus)
        focus._observe(Target(1, 7, 4, (0, 0), "AXTextArea", True, True))
        self.assertIsNone(focus.target)
        editor = Target(1, 2, 4, (0, 0), "AXTextArea", True, True)
        focus._observe(editor)
        self.assertFalse(focus.needs_focus)
        focus._observe(focus.origin)
        self.assertTrue(focus.needs_focus)
        focus._observe(Target(1, 2, 5, (0, 0), "AXTextArea", True, True))
        self.assertTrue(focus.needs_focus)
        focus._observe(editor)
        self.assertFalse(focus.needs_focus)
        self.assertEqual(focus.target, editor)

    def test_focus_must_match_including_caret(self):
        start = Target(1, 2, 3, (4, 0))
        self.assertTrue(start.matches(start))
        for target in [None, Target(1, 2, 3, (5, 0)), Target(1, 2, 4, (4, 0)),
                       Target(1, 3, 3, (4, 0)), Target(2, 2, 3, (4, 0))]:
            self.assertFalse(start.matches(target))
        unknown = Target(1, 2, 3, None)
        self.assertFalse(unknown.matches(unknown))
        self.assertTrue(unknown.matches(unknown, explicit=True))

    def test_menu_copies_full_text_and_keeps_ten(self):
        NSApplication.sharedApplication()
        menu = NSMenu.alloc().init()
        menu.addItemWithTitle_action_keyEquivalent_("Quit", None, "")
        recent = RecentMenu.alloc().initWithMenu_(menu)
        for i in range(12):
            recent.entries.appendleft(str(i) + " 가" * 100)
        recent.menuNeedsUpdate_(recent.sub)
        self.assertEqual(len(recent.entries), 10)
        with patch("scrivo.recovery.copy_text") as copy:
            recent.copyEntry_(recent.sub.itemAtIndex_(1))
            copy.assert_called_once_with("11" + " 가" * 100)
        recent.clearEntries_(None)
        self.assertFalse(recent.entries)

