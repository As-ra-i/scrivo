"""Global hotkey via CGEvent tap."""

import threading
import time

import Quartz
from AppKit import NSApp, NSEvent, NSEventMaskLeftMouseDown, NSEventMaskLeftMouseUp
from Quartz import (
    CGEventTapCreate,
    CGEventMaskBit,
    CGEventGetIntegerValueField,
    CGEventGetFlags,
    CGEventTapEnable,
    CFMachPortCreateRunLoopSource,
    CFRunLoopAddSource,
    CFRunLoopGetCurrent,
    kCGSessionEventTap,
    kCGHeadInsertEventTap,
    kCGEventTapOptionDefault,
    kCGEventKeyDown,
    kCGEventKeyUp,
    kCGEventFlagsChanged,
    kCGEventTapDisabledByTimeout,
    kCGEventTapDisabledByUserInput,
    kCGKeyboardEventKeycode,
    kCGEventFlagMaskCommand,
    kCGEventFlagMaskShift,
    kCFRunLoopCommonModes,
)
from Foundation import NSLog, NSRunLoop, NSRunLoopCommonModes, NSTimer

from scrivo.preferences import Preferences
from scrivo.widgets import _MODIFIER_KEYCODE_FLAG

MODIFIER_MASK = (
    kCGEventFlagMaskCommand | kCGEventFlagMaskShift
    | Quartz.kCGEventFlagMaskControl | Quartz.kCGEventFlagMaskAlternate
)

# Virtual keycode of a lone modifier key -> the device-dependent flag bit that
# is set in the event flags while that specific (left/right) key is held. These
# IOKit NX_DEVICE*KEYMASK values are not exported by PyObjC, so they are
# hard-coded. Used to detect press vs release of a modifier-only push-to-talk
# key on flagsChanged events (where left/right cannot be told apart from the
# device-independent flags alone).
MODIFIER_DEVICE_BIT = {
    0x37: 0x00000008,  # Left Command
    0x36: 0x00000010,  # Right Command
    0x38: 0x00000002,  # Left Shift
    0x3C: 0x00000004,  # Right Shift
    0x3A: 0x00000020,  # Left Option
    0x3D: 0x00000040,  # Right Option
    0x3B: 0x00000001,  # Left Control
    0x3E: 0x00002000,  # Right Control
    0x3F: 0x00800000,  # Fn / Globe (no left/right variant)
}

# Push-to-talk gesture timing (seconds). A press released sooner than
# PTT_TAP_MAX is a "tap" rather than a hold. A tap keeps the recording open
# for PTT_DOUBLE_TAP_WINDOW; a second press inside that window latches the
# recording hands-free until the key is pressed once more, and no second press
# discards it (a stray tap should not transcribe a fraction of a second of
# silence). Holds longer than PTT_TAP_MAX behave as classic push-to-talk.
#
# Capture starts at the key-down, but the overlay and start sound are held
# back until the gesture is confirmed: the press outlasting PTT_TAP_MAX, or a
# second tap landing. So a stray tap never flashes the UI, and a hold's
# feedback arrives PTT_TAP_MAX late (real taps last 50-150 ms, so 0.2 s still
# separates them cleanly).
PTT_TAP_MAX = 0.2
PTT_DOUBLE_TAP_WINDOW = 0.4

# Return and keypad Enter. Pressed with no modifiers while a double-tap latch
# is running, either one finishes the dictation exactly like one more press of
# the push-to-talk key. The key itself is swallowed (down, auto-repeat and up)
# so the target app does not receive a stray newline or submit.
ENTER_KEYCODES = (0x24, 0x4C)


class HotkeyManager:
    """Manages global hotkey via CGEvent tap. Not an NSObject."""

    def __init__(self, delegate):
        self._delegate = delegate
        self._prefs = Preferences()
        self._tap = None
        # Push-to-talk gesture state. Guarded by _ptt_lock because the tap
        # timer fires on its own thread while events arrive on the run loop.
        self._ptt_lock = threading.Lock()
        # Keycode of the PTT key while it is physically down (None otherwise).
        # Single source of truth for "the key is currently held".
        self._ptt_active_keycode = None
        self._ptt_press_ts = 0.0
        # What the current press did: "start" (began a recording), "latch"
        # (second tap of a double tap) or "stop" (ended a latched recording).
        # Decides what the matching release does.
        self._ptt_press_action = None
        # True while a double tap keeps the recording running hands-free.
        self._ptt_latched = False
        # Pending timer after a quick tap, waiting for a possible second tap.
        self._ptt_tap_timer = None
        self._retry_tap = False
        # Pending timer during a press, waiting for it to outlast a tap so
        # the recording UI can be revealed.
        self._ptt_reveal_timer = None
        # Keycode of an Enter press that finished a latch, swallowed until its
        # key-up so auto-repeat and the release never reach the app.
        self._enter_swallow_keycode = None
        self._click_start = None
        self._click_monitor = None
        self._click_expiry = None
        self._setup_tap()

    # --- Push-to-talk gesture state machine -------------------------------

    @staticmethod
    def _spawn(target):
        threading.Thread(target=target, daemon=True).start()

    def _cancel_tap_timer(self):
        """Cancel a pending double-tap timer. Returns True if one was pending."""
        timer, self._ptt_tap_timer = self._ptt_tap_timer, None
        if timer is None:
            return False
        timer.cancel()
        return True

    def _cancel_reveal_timer(self):
        timer, self._ptt_reveal_timer = self._ptt_reveal_timer, None
        if timer is not None:
            timer.cancel()

    def _start_timer(self, interval, fn):
        timer = threading.Timer(interval, fn)
        timer.daemon = True
        timer.start()
        return timer

    def _ptt_pressed(self, keycode):
        """PTT key went down. Ignores auto-repeat while the key stays held."""
        with self._ptt_lock:
            if self._ptt_active_keycode is not None:
                return
            self._ptt_active_keycode = keycode
            self._ptt_press_ts = time.monotonic()

            if self._ptt_latched:
                self._ptt_latched = False
                if self._delegate._recording:
                    # Single press ends a latched recording and transcribes.
                    self._ptt_press_action = "stop"
                    self._spawn(self._delegate.stopRecordingPTT)
                    return
                # The latched recording already ended elsewhere (ESC, error):
                # treat this press as a fresh start.

            if self._cancel_tap_timer():
                # Second tap inside the window: keep the recording that the
                # first tap started running until the next press, and show
                # the UI now that the gesture is confirmed.
                self._ptt_latched = True
                self._ptt_press_action = "latch"
                self._spawn(self._delegate.revealRecordingPTT)
                return

            self._ptt_press_action = "start"
            self._press_clicks = self._click_count()
            self._spawn(self._delegate.startRecordingPTT)
            # Reveal the UI only once the press has outlasted a tap.
            self._ptt_reveal_timer = self._start_timer(PTT_TAP_MAX, self._on_reveal_timeout)

    def _ptt_released(self, keycode):
        """PTT key went up. Returns True if this release belonged to us."""
        with self._ptt_lock:
            if self._ptt_active_keycode != keycode:
                return False
            self._ptt_active_keycode = None
            action, self._ptt_press_action = self._ptt_press_action, None
            if action != "start":
                # Releasing after a latch or a latched-stop press does nothing.
                return True

            held = time.monotonic() - self._ptt_press_ts
            if held >= PTT_TAP_MAX:
                # The reveal timer has normally fired by now; if it is still
                # pending (thread scheduling), reveal before stopping so the
                # start sound is not skipped.
                if self._ptt_reveal_timer is not None:
                    self._cancel_reveal_timer()
                    self._delegate.revealRecordingPTT()
                self._spawn(self._delegate.stopRecordingPTT)
                return True

            # Quick tap: never show the UI for it; leave the recording open so
            # a second tap can latch it, and discard it if none arrives.
            self._cancel_reveal_timer()
            self._ptt_tap_timer = self._start_timer(
                PTT_DOUBLE_TAP_WINDOW, self._on_tap_timeout
            )
            return True

    def _enter_finishes_latch(self):
        """Enter during a latched recording: stop and transcribe it.

        Returns True if the press was used (and must be swallowed).
        """
        with self._ptt_lock:
            if not self._ptt_latched or self._ptt_active_keycode is not None:
                return False
            self._ptt_latched = False
            if not self._delegate._recording:
                # The latch outlived its recording (ESC, error): let Enter through.
                return False
            self._spawn(self._delegate.stopRecordingPTT)
            return True

    def _on_reveal_timeout(self):
        """The press outlasted a tap: it is a hold, so show the recording UI."""
        with self._ptt_lock:
            if self._ptt_reveal_timer is None:
                # Cancelled by a release just as we fired.
                return
            self._ptt_reveal_timer = None
            if self._ptt_active_keycode is None or self._ptt_press_action != "start":
                return
        self._delegate.revealRecordingPTT()

    def _on_tap_timeout(self):
        """No second tap arrived after a quick tap: discard the recording."""
        with self._ptt_lock:
            if self._ptt_tap_timer is None:
                # Cancelled (a second press latched it) just as we fired.
                return
            self._ptt_tap_timer = None
            retry = (self._retry_tap and self._delegate._recording
                     and self._press_clicks == self._click_count())
            self._retry_tap = False
        # Already on the timer thread; no need to spawn another.
        if retry and self._delegate._recent.entries:
            self._delegate.retryFromTap()
        else:
            self._delegate.cancelRecording()

    def _reset_ptt_hold(self):
        """Forget a physical hold whose key-up may have been lost."""
        with self._ptt_lock:
            self._ptt_active_keycode = None
            self._ptt_press_action = None
            self._cancel_reveal_timer()

    def _setup_tap(self):
        self._tap = CGEventTapCreate(
            kCGSessionEventTap,
            kCGHeadInsertEventTap,
            kCGEventTapOptionDefault,
            # Always subscribe key-up and flags-changed too, so push-to-talk
            # (including modifier-only keys) works without rebuilding the tap
            # when the recording mode is toggled in Settings.
            CGEventMaskBit(kCGEventKeyDown)
            | CGEventMaskBit(kCGEventKeyUp)
            | CGEventMaskBit(kCGEventFlagsChanged),
            self._callback,
            None,
        )

        if self._tap is None:
            NSLog("Failed to create CGEvent tap — accessibility not granted")
            return

        source = CFMachPortCreateRunLoopSource(None, self._tap, 0)
        CFRunLoopAddSource(CFRunLoopGetCurrent(), source, kCFRunLoopCommonModes)
        CGEventTapEnable(self._tap, True)

    @staticmethod
    def _click_count():
        # A modifier-click must not become a retry. No pointer subscription needed.
        return Quartz.CGEventSourceCounterForEventType(
            Quartz.kCGEventSourceStateCombinedSessionState, Quartz.kCGEventLeftMouseDown)

    def watch_clicks(self, pending):
        """Main thread only. AppKit delivers copies of other apps' clicks asynchronously."""
        self.stop_clicks()
        if not pending or not pending.active():
            return

        def observe(event):
            if self._delegate._pending is pending and pending.active():
                self._observe_click(pending, event)

        self._click_monitor = NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(
            NSEventMaskLeftMouseDown | NSEventMaskLeftMouseUp, observe)
        self._click_expiry = NSTimer.timerWithTimeInterval_repeats_block_(
            max(0.01, pending.deadline - time.monotonic()), False, lambda _: self.stop_clicks())
        NSRunLoop.mainRunLoop().addTimer_forMode_(self._click_expiry, NSRunLoopCommonModes)

    def stop_clicks(self):
        if self._click_monitor is not None:
            NSEvent.removeMonitor_(self._click_monitor)
            self._click_monitor = None
        if self._click_expiry is not None:
            self._click_expiry.invalidate()
            self._click_expiry = None
        self._click_start = None

    def _observe_click(self, pending, event):
        start, self._click_start = self._click_start, None
        down = event.type() == Quartz.kCGEventLeftMouseDown
        if down:
            pending.sequence += 1
            pending.clicked = None
        if event.modifierFlags() & MODIFIER_MASK or (down and event.clickCount() != 1):
            return
        native = event.CGEvent()
        if native is None:
            return
        x, y = Quartz.CGEventGetLocation(native)
        if down:
            self._click_start = (x, y)
        elif start and abs(x - start[0]) + abs(y - start[1]) < 5:
            self._delegate.inputClicked(pending, (x, y))

    def _callback(self, proxy, event_type, event, refcon):
        # macOS disables the tap on timeout AND on secure input (e.g. a password
        # field steals the event stream). Re-enable on both, otherwise the global
        # hotkey silently dies until the app is restarted.
        if event_type in (kCGEventTapDisabledByTimeout, kCGEventTapDisabledByUserInput):
            if self._tap:
                CGEventTapEnable(self._tap, True)
            # A key-up may have been dropped while the tap was disabled; drop
            # any half-open hold so the next press re-arms cleanly. A latched
            # recording is not tied to the key being down, so it survives.
            self._reset_ptt_hold()
            self._retry_tap = False
            self._enter_swallow_keycode = None
            return event

        if event_type == kCGEventKeyDown:
            self._retry_tap = False

        window = NSApp.keyWindow() if NSApp else None
        if window and getattr(window.firstResponder(), "_capturing", False):
            return event
        mode = "hold" if self._prefs.recording_mode == "hold" else "toggle"

        # --- Push-to-talk (hold) mode ---
        if mode == "hold":
            ptt_keycode = self._prefs.ptt_hotkey_keycode
            ptt_mods = self._prefs.ptt_hotkey_modifiers
            modifier_only = ptt_keycode in MODIFIER_DEVICE_BIT

            if event_type in (kCGEventKeyDown, kCGEventKeyUp):
                keycode = CGEventGetIntegerValueField(event, kCGKeyboardEventKeycode)
                if keycode == self._enter_swallow_keycode:
                    if event_type == kCGEventKeyUp:
                        self._enter_swallow_keycode = None
                    return None
                if (
                    event_type == kCGEventKeyDown
                    and keycode in ENTER_KEYCODES
                    and keycode != ptt_keycode
                    and (CGEventGetFlags(event) & MODIFIER_MASK) == 0
                    and self._enter_finishes_latch()
                ):
                    self._enter_swallow_keycode = keycode
                    return None

            if modifier_only and event_type == kCGEventFlagsChanged:
                keycode = CGEventGetIntegerValueField(event, kCGKeyboardEventKeycode)
                if keycode != ptt_keycode:
                    self._retry_tap = False
                if keycode == ptt_keycode:
                    pressed = bool(CGEventGetFlags(event) & MODIFIER_DEVICE_BIT[ptt_keycode])
                    if pressed:
                        self._ptt_pressed(keycode)
                        allowed = _MODIFIER_KEYCODE_FLAG[keycode] & MODIFIER_MASK
                        self._retry_tap = (self._ptt_press_action == "start" and
                                           CGEventGetFlags(event) & MODIFIER_MASK == allowed)
                    else:
                        self._ptt_released(keycode)
                # Never swallow flagsChanged — that would break the modifier
                # for every other app system-wide.
                return event

            if not modifier_only and event_type == kCGEventKeyDown:
                keycode = CGEventGetIntegerValueField(event, kCGKeyboardEventKeycode)
                flags = CGEventGetFlags(event)
                if keycode == ptt_keycode and (flags & MODIFIER_MASK) == ptt_mods:
                    # Swallow every key-down of the owned key, including the
                    # auto-repeat flood while it stays held.
                    self._ptt_pressed(keycode)
                    self._retry_tap = self._ptt_press_action == "start"
                    return None

            if not modifier_only and event_type == kCGEventKeyUp:
                keycode = CGEventGetIntegerValueField(event, kCGKeyboardEventKeycode)
                # Match on the tracked keycode only — on key-up the modifier
                # flags may already be cleared, so flag matching is unreliable.
                if self._ptt_released(keycode):
                    return None

        # --- Key-down handling shared by both modes (toggle hotkey, retract, ESC) ---
        if event_type == kCGEventKeyDown:
            keycode = CGEventGetIntegerValueField(event, kCGKeyboardEventKeycode)
            flags = CGEventGetFlags(event)

            if mode == "toggle":
                target_keycode = self._prefs.hotkey_keycode
                target_mods = self._prefs.hotkey_modifiers
                if keycode == target_keycode and (flags & MODIFIER_MASK) == target_mods:
                    threading.Thread(
                        target=self._delegate.toggleRecording,
                        daemon=True,
                    ).start()
                    return None

            retract_enabled = self._prefs.retract_last_dictation_enabled
            retract_keycode = self._prefs.retract_hotkey_keycode
            retract_mods = self._prefs.retract_hotkey_modifiers

            if (
                retract_enabled
                and keycode == retract_keycode
                and (flags & MODIFIER_MASK) == retract_mods
            ):
                threading.Thread(
                    target=self._delegate.retractLastDictation,
                    daemon=True,
                ).start()
                return None


            # ESC (0x35) with no modifiers cancels recording
            if keycode == 0x35 and (flags & MODIFIER_MASK) == 0 and self._delegate._recording:
                threading.Thread(
                    target=self._delegate.cancelRecording,
                    daemon=True,
                ).start()
                return None

        return event
