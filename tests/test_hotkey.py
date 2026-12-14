"""Tests for the global hotkey callback, especially push-to-talk dispatch."""

import types
import unittest
from unittest.mock import patch

from Quartz import (
    CGEventCreateKeyboardEvent,
    CGEventSetFlags,
    CGEventSetIntegerValueField,
    kCGKeyboardEventKeycode,
    kCGEventKeyDown,
    kCGEventKeyUp,
    kCGEventFlagsChanged,
    kCGEventFlagMaskAlternate,
    kCGEventFlagMaskShift,
    kCGEventFlagMaskCommand,
)

from scrivo.hotkey import (
    HotkeyManager,
    MODIFIER_DEVICE_BIT,
    PTT_DOUBLE_TAP_WINDOW,
    PTT_TAP_MAX,
)


class _FakePrefs:
    def __init__(self, **kw):
        self.recording_mode = "toggle"
        self.hotkey_keycode = 0x31  # Space
        self.hotkey_modifiers = int(kCGEventFlagMaskAlternate)
        self.ptt_hotkey_keycode = 0x36  # Right Command
        self.ptt_hotkey_modifiers = 0
        self.retract_last_dictation_enabled = False
        self.retract_hotkey_keycode = 0x06
        self.retract_hotkey_modifiers = 0
        self.__dict__.update(kw)


class _FakeDelegate:
    def __init__(self):
        self.calls = []
        self._recent = types.SimpleNamespace(entries=["held"])
        self._recording = False

    def startRecordingPTT(self):
        self.calls.append("start")
        self._recording = True

    def stopRecordingPTT(self):
        self.calls.append("stop")
        self._recording = False

    def revealRecordingPTT(self):
        self.calls.append("reveal")

    def toggleRecording(self):
        self.calls.append("toggle")

    def retractLastDictation(self):
        self.calls.append("retract")

    def retryFromTap(self):
        self._recording = False
        self.calls.append("retryTap")


    def cancelRecording(self):
        self.calls.append("cancel")
        self._recording = False


class _SyncThread:
    """Stand-in for threading.Thread that runs the target synchronously."""

    def __init__(self, target=None, daemon=None, **kw):
        self._target = target

    def start(self):
        if self._target is not None:
            self._target()


class _FakeTimer:
    """Stand-in for threading.Timer that the test fires by hand."""

    instances = []

    def __init__(self, interval, function):
        self.interval = interval
        self.function = function
        self.started = False
        self.cancelled = False
        self.fired = False
        self.daemon = False
        _FakeTimer.instances.append(self)

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True

    def fire(self):
        self.fired = True
        self.function()


def _make_event(keycode, flags):
    ev = CGEventCreateKeyboardEvent(None, keycode, True)
    if ev is None:
        return None
    CGEventSetIntegerValueField(ev, kCGKeyboardEventKeycode, keycode)
    CGEventSetFlags(ev, flags)
    return ev


RCMD_DOWN = 0x10 | int(kCGEventFlagMaskCommand)
RCMD_UP = 0
OPT = int(kCGEventFlagMaskAlternate)
CMD = int(kCGEventFlagMaskCommand)


class HotkeyCallbackTest(unittest.TestCase):
    def setUp(self):
        with patch.object(HotkeyManager, "_setup_tap", lambda self: None):
            self.mgr = HotkeyManager(_FakeDelegate())
        self.mgr._prefs = _FakePrefs()
        self.delegate = self.mgr._delegate
        # Deterministic clock and hand-fired timers.
        self.now = 100.0
        _FakeTimer.instances = []
        self._patches = [
            patch("scrivo.hotkey.time", types.SimpleNamespace(monotonic=lambda: self.now)),
            patch("scrivo.hotkey.threading.Thread", _SyncThread),
            patch("scrivo.hotkey.threading.Timer", _FakeTimer),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()

    def _fire(self, event_type, keycode, flags):
        ev = _make_event(keycode, flags)
        if ev is None:
            self.skipTest("CGEventCreateKeyboardEvent unavailable in this environment")
        return self.mgr._callback(None, event_type, ev, None)

    def _pending_timer(self, interval=PTT_DOUBLE_TAP_WINDOW):
        live = [
            t for t in _FakeTimer.instances
            if t.started and not t.cancelled and not t.fired and t.interval == interval
        ]
        return live[-1] if live else None

    def _reveal_timer(self):
        return self._pending_timer(PTT_TAP_MAX)

    def _hold(self, down, up, keycode=0x36, seconds=1.0):
        """Press, let the reveal timer fire, hold for `seconds`, release."""
        self._fire(kCGEventFlagsChanged if keycode == 0x36 else kCGEventKeyDown, keycode, down)
        timer = self._reveal_timer()
        self.assertIsNotNone(timer)
        self.assertTrue(timer.daemon)
        self.now += PTT_TAP_MAX
        timer.fire()
        self.now += seconds
        self._fire(kCGEventFlagsChanged if keycode == 0x36 else kCGEventKeyUp, keycode, up)

    # --- basics -----------------------------------------------------------

    def test_former_retry_shortcut_passes_through(self):
        self.assertIsNotNone(self._fire(kCGEventKeyDown, 0x09, OPT | kCGEventFlagMaskShift))
        self.assertEqual(self.delegate.calls, [])

    def test_modifier_device_bits(self):
        self.assertEqual(MODIFIER_DEVICE_BIT[0x36], 0x10)  # Right Command
        self.assertEqual(MODIFIER_DEVICE_BIT[0x37], 0x08)  # Left Command
        self.assertEqual(MODIFIER_DEVICE_BIT[0x3D], 0x40)  # Right Option

    def test_modifier_only_ptt_hold_then_release(self):
        self.mgr._prefs.recording_mode = "hold"
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_DOWN)
        # Capture starts at once, but the UI waits for the reveal timer.
        self.assertEqual(self.delegate.calls, ["start"])
        self.assertEqual(self.mgr._ptt_active_keycode, 0x36)
        self.now += PTT_TAP_MAX
        self._reveal_timer().fire()
        self.assertEqual(self.delegate.calls, ["start", "reveal"])
        self.now += 0.5
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_UP)
        self.assertEqual(self.delegate.calls, ["start", "reveal", "stop"])
        self.assertIsNone(self.mgr._ptt_active_keycode)
        self.assertIsNone(self._pending_timer())
        self.assertIsNone(self._reveal_timer())

    def test_release_before_reveal_timer_fires_still_reveals_then_stops(self):
        self.mgr._prefs.recording_mode = "hold"
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_DOWN)
        timer = self._reveal_timer()
        # Held long enough, but the timer thread has not run yet.
        self.now += PTT_TAP_MAX + 0.3
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_UP)
        self.assertEqual(self.delegate.calls, ["start", "reveal", "stop"])
        self.assertTrue(timer.cancelled)
        # A late timer callback must not reveal again.
        timer.fire()
        self.assertEqual(self.delegate.calls, ["start", "reveal", "stop"])

    def test_modifier_only_flagschanged_never_swallowed(self):
        self.mgr._prefs.recording_mode = "hold"
        result = self._fire(kCGEventFlagsChanged, 0x36, RCMD_DOWN)
        # flagsChanged must pass through (return the event), never be swallowed.
        self.assertIsNotNone(result)

    def test_regular_key_ptt_autorepeat_starts_once(self):
        self.mgr._prefs.recording_mode = "hold"
        self.mgr._prefs.ptt_hotkey_keycode = 0x0F  # R
        self.mgr._prefs.ptt_hotkey_modifiers = OPT
        # First key-down starts; auto-repeat key-downs must not re-start.
        r1 = self._fire(kCGEventKeyDown, 0x0F, OPT)
        self.now += PTT_TAP_MAX
        self._reveal_timer().fire()
        self.now += 0.5
        r2 = self._fire(kCGEventKeyDown, 0x0F, OPT)
        r3 = self._fire(kCGEventKeyDown, 0x0F, OPT)
        self.assertEqual(self.delegate.calls, ["start", "reveal"])
        self.assertIsNone(r1)  # owned key swallowed
        self.assertIsNone(r2)
        self.assertIsNone(r3)
        # Release after a real hold stops once.
        ru = self._fire(kCGEventKeyUp, 0x0F, 0)
        self.assertEqual(self.delegate.calls, ["start", "reveal", "stop"])
        self.assertIsNone(ru)
        self.assertIsNone(self.mgr._ptt_active_keycode)

    def test_regular_key_unrelated_keyup_passes_through(self):
        self.mgr._prefs.recording_mode = "hold"
        self.mgr._prefs.ptt_hotkey_keycode = 0x0F
        self.mgr._prefs.ptt_hotkey_modifiers = OPT
        self.assertIsNotNone(self._fire(kCGEventKeyUp, 0x0F, 0))
        self.assertEqual(self.delegate.calls, [])

    # --- tap / double-tap latch --------------------------------------------

    def test_configured_chord_single_tap(self):
        self.mgr._prefs.recording_mode = "hold"
        self.mgr._prefs.ptt_hotkey_keycode = 0x0F
        self.mgr._prefs.ptt_hotkey_modifiers = OPT
        self._fire(kCGEventKeyDown, 0x0F, OPT)
        self._fire(kCGEventKeyUp, 0x0F, 0)
        self._pending_timer().fire()
        self.assertEqual(self.delegate.calls, ["start", "retryTap"])

    def test_click_passes_through_and_drag_cancels(self):
        from Quartz import kCGEventLeftMouseDown as down, kCGEventLeftMouseUp as up
        from unittest.mock import Mock
        pending = types.SimpleNamespace(sequence=0, active=lambda: True, deadline=self.now + 30)
        self.delegate._pending = pending
        self.delegate.inputClicked = Mock()
        event = Mock()
        event.modifierFlags.return_value = 0
        event.clickCount.return_value = 1
        with (patch("scrivo.hotkey.NSEvent") as events,
              patch("scrivo.hotkey.NSTimer") as timers,
              patch("scrivo.hotkey.NSRunLoop"),
              patch("scrivo.hotkey.Quartz.CGEventGetLocation",
                    side_effect=[(1, 1), (1, 1), (1, 1), (50, 1)])):
            self.mgr.watch_clicks(pending)
            observe = events.addGlobalMonitorForEventsMatchingMask_handler_.call_args.args[1]
            for kind in (down, up, down, up):
                event.type.return_value = kind
                observe(event)
            timers.timerWithTimeInterval_repeats_block_.call_args.args[2](None)
            events.removeMonitor_.assert_called_once()
            self.assertIsNone(self.mgr._click_monitor)
        self.delegate.inputClicked.assert_called_once_with(pending, (1, 1))
        self.assertEqual(pending.sequence, 2)

    def test_keyboard_tap_excludes_mouse_and_tracks_in_common_modes(self):
        import Quartz
        with (patch("scrivo.hotkey.CGEventTapCreate") as create,
              patch("scrivo.hotkey.CFMachPortCreateRunLoopSource"),
              patch("scrivo.hotkey.CFRunLoopAddSource") as add,
              patch("scrivo.hotkey.CGEventTapEnable")):
            self.mgr._setup_tap()
            self.assertEqual(create.call_args.args[3], sum(
                Quartz.CGEventMaskBit(k) for k in (kCGEventKeyDown, kCGEventKeyUp, kCGEventFlagsChanged)))
            self.assertEqual(add.call_args.args[-1], Quartz.kCFRunLoopCommonModes)

    def test_option_click_does_not_retry(self):
        self.mgr._prefs.recording_mode = "hold"
        with patch.object(self.mgr, "_click_count", side_effect=[10, 11]):
            self._fire(kCGEventFlagsChanged, 0x36, RCMD_DOWN)
            self._fire(kCGEventFlagsChanged, 0x36, RCMD_UP)
            self._pending_timer().fire()
        self.assertEqual(self.delegate.calls, ["start", "cancel"])

    def test_right_option_waits_for_second_tap(self):
        self.mgr._prefs.recording_mode = "hold"
        self.mgr._prefs.ptt_hotkey_keycode = 0x3D
        self._fire(kCGEventFlagsChanged, 0x3D, OPT | 0x40)
        self._fire(kCGEventFlagsChanged, 0x3D, 0)
        self.assertEqual(self.delegate.calls, ["start"])
        self._pending_timer().fire()
        self.assertEqual(self.delegate.calls, ["start", "retryTap"])
        self._fire(kCGEventFlagsChanged, 0x3D, OPT | 0x40)
        self._fire(kCGEventFlagsChanged, 0x3D, 0)
        timer = self._pending_timer()
        self._fire(kCGEventFlagsChanged, 0x3D, OPT | 0x40)
        timer.fire()
        self.assertEqual(self.delegate.calls[-2:], ["start", "reveal"])

    def test_right_option_as_modifier_does_not_retry(self):
        self.mgr._prefs.recording_mode = "hold"
        self.mgr._prefs.ptt_hotkey_keycode = 0x3D
        self._fire(kCGEventFlagsChanged, 0x3D, OPT | 0x40)
        self._fire(kCGEventKeyDown, 0x0B, OPT)
        self._fire(kCGEventFlagsChanged, 0x3D, 0)
        self._pending_timer().fire()
        self.assertEqual(self.delegate.calls, ["start", "cancel"])

    def test_quick_tap_is_discarded_without_history(self):
        self.delegate._recent.entries.clear()
        self.mgr._prefs.recording_mode = "hold"
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_DOWN)
        reveal = self._reveal_timer()
        self.now += 0.08
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_UP)
        # Recording is still open, waiting for a possible second tap, and the
        # UI reveal was called off by the release.
        self.assertEqual(self.delegate.calls, ["start"])
        self.assertTrue(reveal.cancelled)
        timer = self._pending_timer()
        self.assertIsNotNone(timer)
        self.assertEqual(timer.interval, PTT_DOUBLE_TAP_WINDOW)
        self.assertTrue(timer.daemon)
        timer.fire()
        # Discarded without the UI ever showing.
        self.assertEqual(self.delegate.calls, ["start", "cancel"])
        self.assertFalse(self.mgr._ptt_latched)
        self.assertIsNone(self.mgr._ptt_tap_timer)
        # A stale reveal callback after the tap is a no-op.
        reveal.fire()
        self.assertEqual(self.delegate.calls, ["start", "cancel"])

    def test_double_tap_latches_until_next_press(self):
        self.mgr._prefs.recording_mode = "hold"
        # Tap 1
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_DOWN)
        self.now += 0.08
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_UP)
        timer = self._pending_timer()
        # Tap 2 inside the window: latch, no restart, timer cancelled.
        self.now += 0.15
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_DOWN)
        self.assertTrue(timer.cancelled)
        self.assertTrue(self.mgr._ptt_latched)
        # The second tap confirms the gesture: UI shows now, no restart, and
        # no reveal timer is armed for this press.
        self.assertEqual(self.delegate.calls, ["start", "reveal"])
        self.assertIsNone(self._reveal_timer())
        self.now += 0.08
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_UP)
        # Release of the second tap keeps recording.
        self.assertEqual(self.delegate.calls, ["start", "reveal"])
        self.assertTrue(self.delegate._recording)
        # A late timer callback (race with the cancel) must be a no-op.
        timer.fire()
        self.assertEqual(self.delegate.calls, ["start", "reveal"])
        # Much later, a single press ends the latched recording.
        self.now += 30.0
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_DOWN)
        self.assertEqual(self.delegate.calls, ["start", "reveal", "stop"])
        self.assertFalse(self.mgr._ptt_latched)
        self.assertIsNone(self._reveal_timer())
        self.now += 0.08
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_UP)
        # Its release neither restarts nor schedules a tap timer.
        self.assertEqual(self.delegate.calls, ["start", "reveal", "stop"])
        self.assertIsNone(self._pending_timer())
        # And the next hold works as classic push-to-talk again.
        self._hold(RCMD_DOWN, RCMD_UP)
        self.assertEqual(
            self.delegate.calls,
            ["start", "reveal", "stop", "start", "reveal", "stop"],
        )

    def test_double_tap_with_regular_key_swallows_all_events(self):
        self.mgr._prefs.recording_mode = "hold"
        self.mgr._prefs.ptt_hotkey_keycode = 0x0F
        self.mgr._prefs.ptt_hotkey_modifiers = OPT
        results = []
        results.append(self._fire(kCGEventKeyDown, 0x0F, OPT))
        self.now += 0.08
        results.append(self._fire(kCGEventKeyUp, 0x0F, 0))
        self.now += 0.15
        results.append(self._fire(kCGEventKeyDown, 0x0F, OPT))
        self.now += 0.08
        results.append(self._fire(kCGEventKeyUp, 0x0F, 0))
        self.assertTrue(self.mgr._ptt_latched)
        self.now += 5.0
        results.append(self._fire(kCGEventKeyDown, 0x0F, OPT))
        self.now += 0.08
        results.append(self._fire(kCGEventKeyUp, 0x0F, 0))
        self.assertEqual(results, [None] * 6)
        self.assertEqual(self.delegate.calls, ["start", "reveal", "stop"])

    def test_second_press_after_window_starts_fresh(self):
        self.mgr._prefs.recording_mode = "hold"
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_DOWN)
        self.now += 0.08
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_UP)
        timer = self._pending_timer()
        self.now += PTT_DOUBLE_TAP_WINDOW + 0.1
        timer.fire()
        self.assertEqual(self.delegate.calls, ["start", "retryTap"])
        # A press now is a brand-new hold, not a latch.
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_DOWN)
        self.assertFalse(self.mgr._ptt_latched)
        self.assertEqual(self.delegate.calls, ["start", "retryTap", "start"])

    def test_esc_during_latch_then_press_starts_fresh(self):
        self.mgr._prefs.recording_mode = "hold"
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_DOWN)
        self.now += 0.08
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_UP)
        self.now += 0.15
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_DOWN)
        self.now += 0.08
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_UP)
        self.assertTrue(self.mgr._ptt_latched)
        # ESC cancels the latched recording out from under the hotkey manager.
        self._fire(kCGEventKeyDown, 0x35, 0)
        self.assertEqual(self.delegate.calls, ["start", "reveal", "cancel"])
        # The next press must start a new recording, not try to stop one.
        self.now += 2.0
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_DOWN)
        self.assertEqual(self.delegate.calls, ["start", "reveal", "cancel", "start"])
        self.assertFalse(self.mgr._ptt_latched)

    def test_tap_disabled_resets_hold_but_keeps_latch(self):
        from Quartz import kCGEventTapDisabledByTimeout
        self.mgr._ptt_active_keycode = 0x36
        self.mgr._ptt_press_action = "start"
        self.mgr._ptt_latched = True
        reveal = _FakeTimer(PTT_TAP_MAX, lambda: None)
        reveal.start()
        self.mgr._ptt_reveal_timer = reveal
        ev = _make_event(0, 0)
        if ev is None:
            self.skipTest("CGEventCreateKeyboardEvent unavailable")
        self.mgr._callback(None, kCGEventTapDisabledByTimeout, ev, None)
        self.assertIsNone(self.mgr._ptt_active_keycode)
        self.assertIsNone(self.mgr._ptt_press_action)
        self.assertTrue(reveal.cancelled)
        self.assertIsNone(self.mgr._ptt_reveal_timer)
        self.assertTrue(self.mgr._ptt_latched)

    def _latch(self):
        self.mgr._prefs.recording_mode = "hold"
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_DOWN)
        self.now += 0.08
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_UP)
        self.now += 0.15
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_DOWN)
        self.now += 0.08
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_UP)
        self.assertTrue(self.mgr._ptt_latched)
        self.assertEqual(self.delegate.calls, ["start", "reveal"])

    def test_enter_finishes_latch_and_is_swallowed(self):
        for enter in (0x24, 0x4C):
            with self.subTest(enter=hex(enter)):
                self.delegate.calls.clear()
                self._latch()
                self.now += 5.0
                results = [
                    self._fire(kCGEventKeyDown, enter, 0),
                    self._fire(kCGEventKeyDown, enter, 0),  # auto-repeat
                    self._fire(kCGEventKeyUp, enter, 0),
                ]
                self.assertEqual(results, [None, None, None])
                self.assertEqual(self.delegate.calls, ["start", "reveal", "stop"])
                self.assertFalse(self.mgr._ptt_latched)
                # The next Enter is an ordinary key again.
                self.assertIsNotNone(self._fire(kCGEventKeyDown, enter, 0))
                self.assertIsNotNone(self._fire(kCGEventKeyUp, enter, 0))
                # And the next press of the PTT key starts a fresh recording.
                self.now += 1.0
                self._fire(kCGEventFlagsChanged, 0x36, RCMD_DOWN)
                self.assertEqual(self.delegate.calls[-1], "start")
                self.now += 0.08
                self._fire(kCGEventFlagsChanged, 0x36, RCMD_UP)
                self._pending_timer().fire()

    def test_enter_passes_through_when_not_latched(self):
        self.mgr._prefs.recording_mode = "hold"
        self.assertIsNotNone(self._fire(kCGEventKeyDown, 0x24, 0))
        # During a classic hold Enter is just typed, the hold continues.
        self._fire(kCGEventFlagsChanged, 0x36, RCMD_DOWN)
        self.assertIsNotNone(self._fire(kCGEventKeyDown, 0x24, 0))
        self.assertIsNotNone(self._fire(kCGEventKeyUp, 0x24, 0))
        self.assertEqual(self.delegate.calls, ["start"])

    def test_modified_enter_does_not_finish_latch(self):
        self._latch()
        self.assertIsNotNone(self._fire(kCGEventKeyDown, 0x24, CMD))
        self.assertTrue(self.mgr._ptt_latched)
        self.assertEqual(self.delegate.calls, ["start", "reveal"])

    def test_enter_after_esc_cancelled_latch_passes_through(self):
        self._latch()
        self._fire(kCGEventKeyDown, 0x35, 0)
        self.assertIsNotNone(self._fire(kCGEventKeyDown, 0x24, 0))
        self.assertEqual(self.delegate.calls, ["start", "reveal", "cancel"])

    # --- toggle mode / shared keys -----------------------------------------

    def test_toggle_mode_dispatches_toggle(self):
        self.mgr._prefs.recording_mode = "toggle"
        self._fire(kCGEventKeyDown, 0x31, OPT)
        self.assertEqual(self.delegate.calls, ["toggle"])

    def test_toggle_hotkey_inert_in_hold_mode(self):
        self.mgr._prefs.recording_mode = "hold"
        # Pressing the toggle hotkey (Option+Space) must do nothing in hold mode.
        self._fire(kCGEventKeyDown, 0x31, OPT)
        self.assertEqual(self.delegate.calls, [])

    def test_esc_cancels_while_recording_in_hold_mode(self):
        self.mgr._prefs.recording_mode = "hold"
        self.delegate._recording = True
        self._fire(kCGEventKeyDown, 0x35, 0)  # ESC, no modifiers
        self.assertEqual(self.delegate.calls, ["cancel"])


if __name__ == "__main__":
    unittest.main()
