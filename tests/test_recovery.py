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
        origin = Target(1, 2, None, None, "AXApplication", True)
        pending = PendingClick(origin, 130)
        editor = Target(1, 2, 3, (0, 0), "AXTextArea", True, True)
        with patch("scrivo.recovery.time.monotonic", return_value=129.9) as clock:
            self.assertTrue(pending.accepts(editor))
            for other in [None, origin, Target(1, 2, 3, (0, 2), "AXTextArea", True, True),
                          Target(1, 4, 3, None, "AXTextArea", True, True),
                          Target(4, 2, 3, None, "AXTextArea", True, True)]:
                self.assertFalse(pending.accepts(other))
            clock.return_value = 130
            self.assertFalse(pending.accepts(editor))

    def test_click_guard_rechecks_before_paste(self):
        from threading import Lock
        from unittest.mock import Mock
        from scrivo.main import AppDelegate
        target = Target(1, 2, 3, (0, 0), "AXTextArea", True, True)
        pending = PendingClick(target, float("inf"), clicked=target, text="held")
        app = Mock(_pending=pending, _lock=Lock(), _busy=False, _recording=False)
        with (patch("scrivo.main.timing_log.append"),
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

    def test_paseo_never_pastes_to_the_window_alone(self):
        for field, role in [(None, "AXApplication"), (3, "AXGroup"), (3, "AXWebArea")]:
            start = Target(1, 2, field, None, role, True)
            self.assertFalse(start.matches(start))
            self.assertFalse(start.matches(Target(1, 4, field, None, role, True)))
            self.assertFalse(start.matches(Target(1, 2, 5, None, role, True)))
            other = Target(1, 2, field, None, role)
            self.assertFalse(other.matches(other))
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


class TestSelectForRetract(unittest.TestCase):
    def _target(self, field="F", selection=(10, 0), app=1, window=2):
        from scrivo.recovery import Target
        return Target(app, window, field, selection, "AXTextArea")

    def _run(self, current, before="abc", set_error=0, readback=None):
        from scrivo import recovery
        state = {}

        def set_attr(field, key, value):
            state["set"] = value
            return set_error

        def copy_param(field, key, span, _):
            return 0, before

        def value_get(value, kind, _):
            return True, readback if readback is not None else value

        with patch.object(recovery, "capture", return_value=current), \
             patch.object(recovery.AX, "AXValueCreate", side_effect=lambda kind, rng: rng), \
             patch.object(recovery.AX, "AXUIElementCopyParameterizedAttributeValue", side_effect=copy_param), \
             patch.object(recovery.AX, "AXUIElementSetAttributeValue", side_effect=set_attr), \
             patch.object(recovery.AX, "AXValueGetValue", side_effect=value_get), \
             patch.object(recovery, "_read", side_effect=lambda f, k: state.get("set")):
            return recovery.select_for_retract(self._target(), "abc"), state

    def test_selects_exact_span_before_caret(self):
        ok, state = self._run(self._target())
        self.assertTrue(ok)
        self.assertEqual(state["set"], (7, 3))

    def test_refuses_when_text_differs(self):
        ok, state = self._run(self._target(), before="xyz")
        self.assertFalse(ok)
        self.assertNotIn("set", state)

    def test_refuses_other_field_window_or_app(self):
        for current in (self._target(field="G"), self._target(window=9), self._target(app=5), None):
            ok, _ = self._run(current)
            self.assertFalse(ok)

    def test_refuses_selection_or_unknown_caret(self):
        for sel in ((10, 2), None, (1, 0)):
            ok, _ = self._run(self._target(selection=sel))
            self.assertFalse(ok)

    def test_refuses_when_selection_did_not_stick(self):
        ok, _ = self._run(self._target(), readback=(0, 0))
        self.assertFalse(ok)

    def test_emoji_uses_utf16_length(self):
        from scrivo.recovery import _utf16_len
        self.assertEqual(_utf16_len("👍🏽a"), 5)
