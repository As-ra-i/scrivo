"""Scrivo macOS app — entry point."""

import math
import os
import sys
import threading
import time

os.environ["TOKENIZERS_PARALLELISM"] = "false"

import objc
from AppKit import (
    NSApplication,
    NSApp,
    NSObject,
    NSApplicationActivationPolicyAccessory,
    NSAlert,
    NSAlertFirstButtonReturn,
    NSWorkspace,
)
from AppKit import NSTimer
from Foundation import NSLog, NSURL
import ApplicationServices

from scrivo import APP_BUNDLE_IDENTIFIER
from scrivo.locales import t
from scrivo.preferences import Preferences
from scrivo.status_bar import StatusBarController
from scrivo.hotkey import HotkeyManager
from scrivo.recovery import PendingClick, RecentMenu, RecordingFocus, capture, select_for_retract, wording
from scrivo.widgets import format_shortcut
from scrivo.overlay import OverlayController
from scrivo.onboarding import OnboardingWindowController
from scrivo import launch_at_login, transcriber, sounds, timing_log, updater
from scrivo.recorder import Recorder
from scrivo.clipboard import delete_selection, paste_and_restore


class AppDelegate(NSObject):
    def init(self):
        self = objc.super(AppDelegate, self).init()
        if self is None:
            return None
        self._prefs = Preferences()
        self._recorder = Recorder()
        # Transcribes the current recording while it is still being made.
        self._live = None
        self._recording = False
        # True from the moment a recording stops until its transcription+paste
        # finishes (or errors). Guarded by _lock. Blocks a new recording from
        # starting mid-transcription, which would corrupt the clipboard swap.
        self._busy = False
        self._lock = threading.Lock()
        # Push-to-talk: monotonic timestamp of the current hold's start, and the
        # minimum hold duration that counts as a real recording (shorter holds
        # are treated as accidental taps and discarded).
        self._ptt_start_ts = 0.0
        self._PTT_MIN_HOLD = 0.15
        # Push-to-talk starts capturing silently; the overlay and start sound
        # appear only once the hotkey manager confirms the gesture (a real
        # hold or a double tap), so a stray tap never flashes the UI.
        self._ptt_revealed = False
        self._overlay = None
        self._status_bar = None
        self._hotkey = None
        self._settings_wc = None
        self._load_retries = 0
        self._onboarding_wc = None
        self._updater = updater.SparkleUpdater()
        self._last_dictation_text = None
        self._last_dictation_target = None
        self._pending = None
        self._pending_timer = None
        # Idle unload: a one-shot timer that releases the model after the
        # configured inactivity period. (Re)armed whenever the app returns to an
        # idle state; cancelled when a recording starts.
        self._idle_timer = None
        return self

    def applicationDidFinishLaunching_(self, notification):
        # Initialize locale before any UI construction
        from scrivo.locales import set_locale, resolve_system_locale
        ui_lang = self._prefs.ui_language
        if ui_lang is None:
            ui_lang = resolve_system_locale()
        set_locale(ui_lang)

        self._status_bar = StatusBarController.alloc().initWithDelegate_(self)
        self._overlay = OverlayController.alloc().init()
        self._overlay.on_hold_closed = self._cancel_pending
        self._recent = RecentMenu.alloc().initWithMenu_(self._status_bar._menu)
        self._recent.on_clear = self._clear_recent
        self._recent.on_copy = self._copied_recent
        self._updater.start()
        launch_at_login.ensure_registered(self._prefs.launch_at_login)

        if not self._prefs.onboarding_completed or not transcriber.is_model_cached(self._prefs.model_id):
            self._prefs.onboarding_completed = False
            self._onboarding_wc = (
                OnboardingWindowController.alloc()
                .initWithPreferences_statusBar_onComplete_(
                    self._prefs,
                    self._status_bar,
                    self._onboarding_finished,
                )
            )
            self._onboarding_wc.show()
        else:
            self._check_permissions()

    def _onboarding_finished(self):
        """Called when onboarding wizard completes."""
        self._hotkey = HotkeyManager(self)
        self._status_bar.setStatus_("ready")
        self._schedule_idle_unload()
        NSLog("Scrivo ready.")

    def _check_permissions(self):
        """Check all permissions and prompt user step by step."""
        import AVFoundation

        ax_ok = ApplicationServices.AXIsProcessTrustedWithOptions(
            {ApplicationServices.kAXTrustedCheckOptionPrompt: False}
        )
        mic_status = AVFoundation.AVCaptureDevice.authorizationStatusForMediaType_(
            AVFoundation.AVMediaTypeAudio
        )
        mic_ok = mic_status == 3  # Authorized

        if ax_ok and mic_ok:
            self._all_permissions_granted()
            return

        # Build permission prompt
        missing = []
        if not ax_ok:
            missing.append(t("alerts.permissions_required.accessibility"))
        if not mic_ok:
            missing.append(t("alerts.permissions_required.microphone"))

        alert = NSAlert.alloc().init()
        alert.setMessageText_(t("alerts.permissions_required.title"))
        alert.setInformativeText_(
            t("alerts.permissions_required.message", permissions="\n".join(missing))
        )
        alert.addButtonWithTitle_(t("common.grant"))
        alert.runModal()

        # Request accessibility first if needed
        if not ax_ok:
            ApplicationServices.AXIsProcessTrustedWithOptions(
                {ApplicationServices.kAXTrustedCheckOptionPrompt: True}
            )

        # Request microphone if needed
        if not mic_ok and mic_status == 0:  # NotDetermined
            AVFoundation.AVCaptureDevice.requestAccessForMediaType_completionHandler_(
                AVFoundation.AVMediaTypeAudio, lambda granted: None
            )

        # Poll until all permissions granted
        self._status_bar.setStatus_("waiting_permissions")
        NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            2.0, self, "pollPermissions:", None, True
        )

    @objc.typedSelector(b"v@:@")
    def pollPermissions_(self, timer):
        import AVFoundation
        ax_ok = ApplicationServices.AXIsProcessTrustedWithOptions(
            {ApplicationServices.kAXTrustedCheckOptionPrompt: False}
        )
        mic_ok = AVFoundation.AVCaptureDevice.authorizationStatusForMediaType_(
            AVFoundation.AVMediaTypeAudio
        ) == 3
        if ax_ok and mic_ok:
            timer.invalidate()
            self._all_permissions_granted()

    def _all_permissions_granted(self):
        self._status_bar.setStatus_("loading_model")
        threading.Thread(target=self._load_model, daemon=True).start()

    def _load_model(self):
        try:
            transcriber.load(self._prefs)
        except Exception as e:
            NSLog(f"Model load failed: {e}")
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "showModelError:", str(e), True
            )
            return

        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "modelDidLoad:", None, False
        )

    @objc.typedSelector(b"v@:@")
    def showModelError_(self, error_msg):
        self._load_retries += 1
        if self._load_retries > 3:
            self._status_bar.setStatus_("error_model")
            return
        alert = NSAlert.alloc().init()
        alert.setMessageText_(t("alerts.model_failed.title"))
        alert.setInformativeText_(str(error_msg))
        alert.addButtonWithTitle_(t("common.retry"))
        alert.addButtonWithTitle_(t("common.dismiss"))
        response = alert.runModal()
        if response == NSAlertFirstButtonReturn:
            threading.Thread(target=self._load_model, daemon=True).start()
        else:
            self._status_bar.setStatus_("error_model")

    @objc.typedSelector(b"v@:@")
    def modelDidLoad_(self, _):
        self._load_retries = 0
        self._hotkey = HotkeyManager(self)
        self._status_bar.setStatus_("ready")
        self._schedule_idle_unload()
        NSLog("Scrivo ready.")

    # --- Idle model unload ---

    def _cancel_idle_timer(self):
        timer = self._idle_timer
        self._idle_timer = None
        if timer is not None:
            timer.cancel()

    def _schedule_idle_unload(self):
        """(Re)arm the idle-unload timer from the current preference."""
        self._cancel_idle_timer()
        minutes = self._prefs.idle_unload_minutes
        if minutes <= 0 or not transcriber.is_model_loaded():
            return
        timer = threading.Timer(minutes * 60, self._idle_unload)
        timer.daemon = True
        self._idle_timer = timer
        timer.start()

    def _idle_unload(self):
        """Timer callback: release the model unless work is in flight."""
        with self._lock:
            if self._recording or self._busy:
                return
            freed = transcriber.unload()
        if freed:
            NSLog("Scrivo: model unloaded after idle period.")
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "showIdleUI:", None, False
            )

    @objc.typedSelector(b"v@:@")
    def showIdleUI_(self, _):
        self._status_bar.setStatus_("idle")

    def idleUnloadChanged(self):
        """Settings changed the idle period: rearm (or disarm) the timer."""
        with self._lock:
            if self._recording or self._busy:
                return
        self._schedule_idle_unload()

    def _reload_model_in_background(self):
        """Start bringing the model back while the user is still speaking."""
        if transcriber.is_model_loaded():
            return

        def _load():
            try:
                transcriber.ensure_loaded(self._prefs)
            except Exception as e:
                # The transcription path retries ensure_loaded() and surfaces
                # the error to the user; here we only log it.
                NSLog(f"Background model reload failed: {e}")

        threading.Thread(target=_load, daemon=True).start()

    def toggleRecording(self):
        with self._lock:
            if self._busy:
                return
            if not self._recording:
                self._start_recording()
            else:
                self._stop_recording()

    def startRecordingPTT(self):
        """Push-to-talk key pressed: begin capturing right away, quietly.

        The overlay and start sound wait for revealRecordingPTT, which the
        hotkey manager calls once the press outlasts a tap or a second tap
        lands. A stray tap is discarded without the UI ever showing.
        """
        with self._lock:
            if self._busy:
                return
            if not self._recording:
                self._ptt_start_ts = time.monotonic()
                self._ptt_revealed = False
                self._start_recording(quiet=True)

    def revealRecordingPTT(self):
        """Push-to-talk gesture confirmed: show the recording UI (idempotent)."""
        with self._lock:
            if not self._recording or self._ptt_revealed:
                return
            self._ptt_revealed = True
        sounds.play(self._prefs.sound_start, self._prefs.start_volume)
        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "showRecordingUI:", None, False
        )

    def stopRecordingPTT(self):
        """Push-to-talk key released: stop and transcribe, or discard a quick tap."""
        with self._lock:
            if not self._recording:
                return
            too_short = (time.monotonic() - self._ptt_start_ts) < self._PTT_MIN_HOLD
            if not too_short:
                self._stop_recording()
                return
            # Accidental tap: discard the recording instead of transcribing silence.
            self._recording = False

        self._discard_recording()

        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "dismissAndResetUI:", None, False
        )

    @objc.python_method
    def _clear_recent(self):
        self._cancel_pending()
        self._last_dictation_text = None
        if not self._recording and not self._busy:
            self._overlay.dismiss()

    def _start_recording(self, quiet=False):
        """Called with _lock held. quiet=True skips the start sound and the
        overlay; revealRecordingPTT shows them later."""
        self._recording = True
        if self._pending is not None:
            self._pending = None
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "syncClickMonitor:", None, False)
        # AX calls to a slow editor must not block microphone start or key-up.
        self._focus = RecordingFocus()
        self._focus.start()
        self._cancel_idle_timer()
        self._reload_model_in_background()
        if not quiet:
            sounds.play(self._prefs.sound_start, self._prefs.start_volume)
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "showRecordingUI:", None, False
            )

        def level_cb(level):
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "updateRecordingLevel:", float(level), False
            )

        try:
            self._recorder.start(
                device=self._prefs.mic_device,
                level_callback=level_cb,
            )
        except RuntimeError as e:
            self._focus.stop()
            self._recording = False
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "showErrorUI:", str(e), False
            )
            return

        # Start transcribing what is being said right away, so that only the
        # last second or two is left to do when the key is released.
        self._live = transcriber.LiveTranscription(
            self._prefs, self._recorder.snapshot, seconds=self._recorder.seconds
        )
        self._live.start()

    def _discard_recording(self):
        """Stop the microphone and throw the take away (stray tap, cancel)."""
        self._focus.stop()
        live, self._live = self._live, None
        if live is not None:
            live.cancel()
        try:
            self._recorder.finish(wait=0)
        except Exception:
            pass

    def _stop_recording(self):
        # Called with _lock held. Mark busy until transcription+paste completes
        # so a new recording can't start and race the in-flight clipboard swap.
        stopped_at = time.monotonic()
        self._focus.stop()
        self._recording = False
        self._busy = True
        # Remember a click even if the last ASR pass hasn't finished yet.
        seconds = self._prefs.click_paste_seconds
        if seconds and self._focus.origin is not None:
            self._pending = PendingClick(self._focus.origin, stopped_at + seconds)
        live, self._live = self._live, None
        if live is not None:
            # Before anything else: a background pass in flight stops after
            # its current token instead of running on while we tidy up.
            live.release()
        sounds.play(self._prefs.sound_stop, self._prefs.stop_volume)

        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "showTranscribingUI:", None, False
        )

        threading.Thread(
            target=self._transcribe_and_paste,
            args=(live, stopped_at),
            daemon=True,
        ).start()

    def _log_recording_diagnostics(self, take):
        """Log which mic captured the take and how loud it was."""
        device = self._recorder.last_device_name or "?"
        peak = self._recorder.last_peak_level
        seconds = len(take[0]) / take[1] if take else 0.0
        # The device name can identify the user; keep it out of the system log.
        NSLog(f"Scrivo recording: peak_level={peak:.3f} seconds={seconds:.2f}")
        # Reflect the device actually used in the menu bar.
        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "updateMicDisplay:", device, False
        )

    def _keep_last_recording(self, take):
        """Debug aid (hidden pref): save the take as last-recording.wav."""
        if self._prefs.keep_last_recording:
            self._save_take(take, "last-recording.wav")

    def _save_take(self, take, name):
        """Write a take to ~/Library/Logs/scrivo/<name>, replacing the old one."""
        if not take:
            return
        try:
            from scrivo.recorder import write_wav
            log_dir = os.path.expanduser("~/Library/Logs/Scrivo")
            os.makedirs(log_dir, exist_ok=True)
            write_wav(os.path.join(log_dir, name), take[0], take[1])
        except Exception as e:
            NSLog(f"Scrivo: could not save {name}: {e}")

    @objc.typedSelector(b"v@:@")
    def updateMicDisplay_(self, device_name):
        self._status_bar.setMicDisplay_(str(device_name))

    def _transcribe_and_paste(self, live, stopped_at: float):
        take = None
        try:
            take = self._recorder.finish()
            capture = self._recorder.capture_stats()
            if take is None:
                if live is not None:
                    live.cancel()
                self._log_recording_diagnostics(take)
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "transcriptionComplete:", None, False
                )
                return

            started = time.monotonic()
            if live is not None:
                text = live.finish(*take)
                model_wait_ms = live.model_wait_ms
            else:
                transcriber.ensure_loaded(self._prefs)
                model_wait_ms = (time.monotonic() - started) * 1000
                text = transcriber.transcribe_audio(
                    transcriber.resample(*take), self._prefs
                )
            transcribed = time.monotonic()

            def pasted():
                self._last_dictation_text = text
                self._log_timing(stopped_at, started, model_wait_ms, transcribed, capture)
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "transcriptionComplete:", text, False
                )

            if text:
                self._recent.entries.appendleft(text)
                self._last_dictation_text = None
                self._deliver(text, self._focus.result(), pasted)
            else:
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "transcriptionComplete:", None, False
                )
            self._log_recording_diagnostics(take)
        except Exception as e:
            if live is not None:
                live.cancel()
            # The speech cannot be redone by the app, but audio stays on disk
            # only when the user opted into diagnostics.
            if self._prefs.keep_last_recording:
                self._save_take(take, "failed-recording.wav")
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "showErrorUI:", str(e), False
            )
        finally:
            self._keep_last_recording(take)

    @objc.python_method
    def _deliver(self, text, target, pasted, explicit=False, tap=False):
        def safe():
            current = capture(require_editor=True) if tap else capture()
            if tap and (current is None or not current.editable):
                return False
            return target is not None and target.matches(current, explicit=explicit)

        if not safe() or not paste_and_restore(text, after_paste=pasted, guard=safe):
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "holdDictation:", text, False
            )
        else:
            self._last_dictation_target = target

    @objc.python_method
    def inputClicked(self, pending, point):
        sequence = pending.sequence

        def resolve():
            # Wait for the app to publish its focused control after mouse-up.
            for delay in (0, 0.08, 0.15, 0.25):
                if delay:
                    time.sleep(delay)
                if self._pending is not pending or sequence != pending.sequence or not pending.active():
                    return
                target = capture(click=point)
                if pending.accepts(target):
                    break
            else:
                timing_log.append("click_paste=no_matching_editor")
                return
            with self._lock:
                if (self._pending is not pending or sequence != pending.sequence
                        or not pending.accepts(target)):
                    return
                pending.clicked = target
                if not pending.text:
                    return
            self._paste_clicked(pending, sequence)

        # The destination may still be publishing the new focus after mouse-up.
        timer = threading.Timer(0.06, resolve)
        timer.daemon = True
        timer.start()

    @objc.python_method
    def _paste_clicked(self, pending, sequence):
        with self._lock:
            if (self._pending is not pending or self._busy or self._recording
                    or sequence != pending.sequence or not pending.active()):
                return
            clicked = pending.clicked
            if clicked is None or not pending.text:
                return
            target = clicked
            self._busy = True

        def safe():
            current = capture(require_editor=True)
            return (pending.accepts(current) and target.matches(current)
                    and self._pending is pending and sequence == pending.sequence)

        try:
            if safe() and paste_and_restore(pending.text, guard=safe):
                timing_log.append("click_paste=posted")
                self._last_dictation_text = pending.text
                self._last_dictation_target = target
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "transcriptionComplete:", pending.text, False)
                return
        except Exception as exc:
            self.performSelectorOnMainThread_withObject_waitUntilDone_("showErrorUI:", str(exc), False)
            return
        timing_log.append("click_paste=focus_changed")
        with self._lock:
            self._busy = False

    @objc.python_method
    def _copied_recent(self):
        if self._pending is not None and self._pending.text:
            self._overlay.dismiss()
        self._cancel_pending()

    @objc.python_method
    def _cancel_pending(self):
        self._pending = None
        if self._hotkey is not None:
            self._hotkey.stop_clicks()
        self._stop_pending_timer()

    @objc.python_method
    def _stop_pending_timer(self):
        if self._pending_timer is not None:
            self._pending_timer.invalidate()
            self._pending_timer = None

    def retryFromTap(self):
        with self._lock:
            if self._busy or not self._recording or self._ptt_revealed:
                return
            text = next(iter(self._recent.entries.copy()), None)
            self._recording = False
            self._pending = None
            self._busy = True

        self._discard_recording()
        if not text:
            self.performSelectorOnMainThread_withObject_waitUntilDone_("dismissAndResetUI:", None, False)
            return

        def pasted():
            self._last_dictation_text = text
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "transcriptionComplete:", text, False
            )

        try:
            self._deliver(text, self._focus.origin, pasted, explicit=True, tap=True)
        except Exception as exc:
            self.performSelectorOnMainThread_withObject_waitUntilDone_("showErrorUI:", str(exc), False)

    @objc.typedSelector(b"v@:@")
    def holdDictation_(self, text):
        self._stop_pending_timer()
        self._overlay.dismiss()
        self._status_bar.setStatus_("ready")
        self._schedule_idle_unload()
        with self._lock:
            self._busy = False
            pending = self._pending
            if pending is not None:
                pending.text = str(text)
        self._overlay.hold_(text)
        timing_log.append("click_paste=waiting" if pending and pending.active() else "click_paste=inactive")
        self.refreshHeldHint_(None)
        if pending is not None and pending.active():
            self._pending_timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                0.25, self, "refreshHeldHint:", None, True)
            if pending.clicked is not None:
                threading.Thread(target=self._paste_clicked, args=(pending, pending.sequence),
                                 daemon=True).start()

    @objc.typedSelector(b"v@:@")
    def refreshHeldHint_(self, timer):
        pending = self._pending
        if timer is not None and (timer != self._pending_timer or (pending and not pending.text)):
            timer.invalidate()
            return
        if pending is not None and pending.active():
            seconds = math.ceil(pending.deadline - time.monotonic())
            hint = wording(f"입력칸 클릭 시 자동 입력  {seconds}초",
                           f"Click a field to paste  {seconds}s")
        else:
            self._cancel_pending()
            if self._prefs.recording_mode == "hold":
                key = format_shortcut(self._prefs.ptt_hotkey_keycode, self._prefs.ptt_hotkey_modifiers)
                hint = wording(f"{key} 한 번 눌러 다시 입력", f"Tap {key} to retry")
            else:
                hint = wording("최근 전사에서 복사 가능", "Copy from Recent dictations")
        self._overlay._caption.hint.setStringValue_(hint)

    def _log_timing(self, stopped_at, started, model_wait_ms, transcribed, capture):
        """Record where the time between key release and pasted text went."""
        try:
            done = time.monotonic()
            stats = transcriber.last_timing
            line = timing_log.format_line(
                release_to_asr_ms=(started - stopped_at) * 1000,
                model_wait_ms=model_wait_ms,
                asr_ms=(transcribed - started) * 1000,
                paste_ms=(done - transcribed) * 1000,
                total_ms=(done - stopped_at) * 1000,
                audio_s=stats.get("audio_s"),
                decode_ms=stats.get("decode_ms"),
                generate_ms=stats.get("generate_ms"),
                tokens=stats.get("tokens"),
                numbers_ms=stats.get("numbers_ms"),
                passes=stats.get("passes"),
                background_ms=stats.get("background_ms"),
                final_generated=stats.get("final_generated"),
                mic_start_ms=self._recorder.start_latency_ms,
                mic_close_ms=self._recorder.last_close_ms,
                mic_block=capture.get("block_frames"),
                mic_overflows=capture.get("overflows"),
                mic_lost_ms=capture.get("lost_ms"),
            )
            NSLog(f"Scrivo timing: {line}")
            timing_log.append(line)
        except Exception as e:  # timing must never break a dictation
            NSLog(f"Scrivo: timing log failed: {e}")

    # --- UI update selectors (must run on main thread) ---

    @objc.typedSelector(b"v@:@")
    def showRecordingUI_(self, _):
        self._stop_pending_timer()
        self._overlay.showRecording()
        self._status_bar.setStatus_("recording")
        self._status_bar.setRecording_(True)

    @objc.typedSelector(b"v@:@")
    def updateRecordingLevel_(self, level):
        self._overlay._current_level = float(level)
        live = self._live
        if live and self._recording:
            self._overlay.preview_needsFocus_(live.preview, self._focus.needs_focus)

    @objc.typedSelector(b"v@:@")
    def syncClickMonitor_(self, _):
        if self._hotkey is not None:
            self._hotkey.watch_clicks(self._pending)

    @objc.typedSelector(b"v@:@")
    def showTranscribingUI_(self, _):
        self.syncClickMonitor_(None)
        self._overlay.showTranscribing()
        self._status_bar.setStatus_("transcribing")
        self._status_bar.setRecording_(False)

    @objc.typedSelector(b"v@:@")
    def showErrorUI_(self, message):
        self._cancel_pending()
        with self._lock:
            self._busy = False
        self._overlay.showError_(str(message))
        self._status_bar.setStatus_("ready")
        self._status_bar.setRecording_(False)
        self._schedule_idle_unload()

    @objc.typedSelector(b"v@:@")
    def transcriptionComplete_(self, text):
        self._cancel_pending()
        with self._lock:
            self._busy = False
        self._overlay.dismiss()
        self._status_bar.setStatus_("ready")
        self._schedule_idle_unload()

    def cancelRecording(self):
        """Cancel recording: stop mic, discard audio, dismiss overlay."""
        with self._lock:
            if not self._recording:
                return
            self._recording = False

        self._discard_recording()

        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "dismissAndResetUI:", None, False
        )

    @objc.typedSelector(b"v@:@")
    def dismissAndResetUI_(self, _):
        with self._lock:
            self._busy = False
        self._overlay.dismiss()
        self._status_bar.setStatus_("ready")
        self._status_bar.setRecording_(False)
        self._schedule_idle_unload()

    def retractLastDictation(self):
        text = self._last_dictation_text
        if (
            not self._prefs.retract_last_dictation_enabled
            or not text
            or self._recording
        ):
            return

        # Only delete what can be proven to still be our text in the same
        # field; anything uncertain leaves the document untouched.
        if select_for_retract(self._last_dictation_target, text):
            delete_selection()
        self._last_dictation_text = None
        self._last_dictation_target = None

    # --- Update check ---

    def checkForUpdates(self):
        """Called from menu bar item click."""
        if not self._updater.check_for_updates():
            self._open_external_url(updater.REPOSITORY_RELEASES_URL)

    def autoUpdateCheckEnabled(self) -> bool | None:
        """Return Sparkle's automatic-check setting if Sparkle is available."""
        return self._updater.automatically_checks_for_updates()

    @objc.python_method
    def setAutoUpdateCheckEnabled(self, enabled: bool):
        """Persist automatic-check setting through Sparkle, with source fallback.

        Marked python_method: it is only ever called from Python (settings.py),
        and its name would otherwise map to a zero-argument ObjC selector, which
        strict PyObjC (>=12) rejects as an arity mismatch.
        """
        if not self._updater.set_automatically_checks_for_updates(enabled):
            self._prefs.auto_update_check = enabled

    def _open_external_url(self, url: str) -> bool:
        if not url:
            return False
        ns_url = NSURL.URLWithString_(url)
        if ns_url is None:
            return False
        return bool(NSWorkspace.sharedWorkspace().openURL_(ns_url))

    @objc.typedSelector(b"v@:@")
    def openExternalURL_(self, url):
        self._open_external_url(str(url))

    def openSettings(self):
        from scrivo.settings import SettingsWindowController
        if self._settings_wc is None:
            self._settings_wc = SettingsWindowController.alloc().initWithPreferences_(self._prefs)
        self._settings_wc.showWindow_(None)
        self._settings_wc.window().makeKeyAndOrderFront_(None)
        NSApp.activateIgnoringOtherApps_(True)

    def invalidateSettingsWindow(self):
        """Force settings window to be recreated (after language change)."""
        self._settings_wc = None


def main():
    # PyInstaller safety: if anything in the stack ever starts a multiprocessing
    # child, the frozen child re-executes this entry point. Without this call it
    # would load the model and spawn again, fork-bombing the machine
    # (2026-09-06: a frozen diagnostic build did exactly that, 24 x 2.7 GB).
    import multiprocessing
    multiprocessing.freeze_support()

    # Single-instance check: exit immediately if already running
    from AppKit import NSRunningApplication
    running = NSRunningApplication.runningApplicationsWithBundleIdentifier_(
        APP_BUNDLE_IDENTIFIER
    )
    my_pid = os.getpid()
    for r in running:
        if r.processIdentifier() != my_pid:
            sys.exit(0)

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)

    delegate = AppDelegate.alloc().init()
    app.setDelegate_(delegate)
    app.run()


if __name__ == "__main__":
    main()
