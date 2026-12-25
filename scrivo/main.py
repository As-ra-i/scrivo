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
from Foundation import NSLog, NSURL, NSOperationQueue

from scrivo import APP_BUNDLE_IDENTIFIER, APP_NAME, IS_BETA, STABLE_BUNDLE_IDENTIFIER
from scrivo.locales import t
from scrivo.preferences import Preferences
from scrivo.status_bar import StatusBarController
from scrivo.hotkey import HotkeyManager
from scrivo.recovery import PendingClick, RecentMenu, RecordingFocus, capture
from scrivo.widgets import format_shortcut
from scrivo.overlay import OverlayController
from scrivo.onboarding import TOUR_VERSION, OnboardingWindowController
from scrivo import install_disk, launch_at_login, permissions, samples, transcriber, sounds, timing_log, updater
from scrivo.audio_devices import input_lease, selected_name
from scrivo.permissions import Mic, label
from scrivo.recorder import InputBusy, NoInput, Recorder
from scrivo.clipboard import paste_and_restore
from scrivo.dictionary import CorrectionTracker, make_entry
from scrivo.ducking import Ducker
from scrivo.editing import CorrectionWatch
from scrivo.writing import WritingSession
from scrivo.writing_labels import w


class AppDelegate(NSObject):
    def init(self):
        self = objc.super(AppDelegate, self).init()
        if self is None:
            return None
        self._prefs = Preferences()
        self._recorder = Recorder(lease=input_lease)
        self._ducker = Ducker(lambda: self._prefs.duck_enabled)
        self._manual_copy = False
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
        self._tour_wc = None  # the tour, seen again from Settings
        self._samples = samples.SampleStore()
        self._sample_ok = False
        self._load_retries = 0
        self._onboarding_wc = None
        self._updater = updater.SparkleUpdater()
        self._last_dictation_text = None
        self._last_dictation_target = None
        self._writing = None
        self._recent_protected = False
        self._last_protected = False
        self._corrections = CorrectionTracker()
        self._watch = CorrectionWatch()
        self._suggestions = []
        self._card_due = False
        self._learning_generation = 0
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
        self._overlay.input_meter = self._recorder
        self._overlay.on_hold_closed = self._cancel_pending
        self._overlay.on_suggestion = self._suggestion_answered
        self._restore_learning()
        self._recent = RecentMenu.alloc().initWithMenu_(self._status_bar._menu)
        self._recent.on_clear = self._clear_recent
        self._recent.on_copy = self._copied_recent
        if not IS_BETA:
            self._updater.start()
        launch_at_login.ensure_registered(self._prefs.launch_at_login)
        self._ducker.recover()
        install_disk.eject_after_install()

        # A beta copies the stable app's settings, so "completed" isn't its own.
        # People updating the stable app have been through setup: no tour.
        if (not self._prefs.onboarding_completed
                or (IS_BETA and self._prefs.tour_version < TOUR_VERSION)
                or not transcriber.is_model_cached(self._prefs.model_id)):
            self._prefs.onboarding_completed = False
            self._status_bar.setStatus_("waiting_permissions")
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
        self._onboarding_wc = None
        self._start_hotkey()

    def _check_permissions(self):
        access = permissions.read()
        if access.ready:
            self._all_permissions_granted()
        else:
            self._recover_permissions(self._all_permissions_granted)

    @objc.python_method
    def _recover_permissions(self, resume, *, shortcut_failed=False):
        """One visible guide, no overlapping system prompts or blind polling."""
        if self._onboarding_wc is not None:
            self._onboarding_wc.show()
            return
        if self._tour_wc is not None:
            self._tour_wc._finish()  # one window at a time; access comes first
        self._status_bar.setStatus_("waiting_permissions")
        self._onboarding_wc = (
            OnboardingWindowController.alloc()
            .initWithPreferences_statusBar_onComplete_(self._prefs, self._status_bar, resume)
        )
        self._onboarding_wc.show_permissions(shortcut_failed=shortcut_failed)

    def _start_hotkey(self):
        self._onboarding_wc = None
        if not permissions.read().ready:
            self._recover_permissions(self._start_hotkey)
            return
        if not self.connectShortcut():
            # A positive AX check alone doesn't prove a shortcut tap works.
            self._recover_permissions(self._start_hotkey, shortcut_failed=True)
            return
        self._status_bar.setStatus_("ready")
        self._schedule_idle_unload()
        NSLog("Scrivo ready.")

    @objc.python_method
    def connectShortcut(self):
        if not permissions.read().ready or self._recording or self._busy:
            return False
        if self._hotkey is None:
            shortcut = HotkeyManager(self)
            if not shortcut.available:
                return False
            self._hotkey = shortcut
        if not self._hotkey.available:
            return False
        return True

    def _all_permissions_granted(self):
        self._onboarding_wc = None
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
        self._start_hotkey()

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

    @objc.python_method
    def useSystemInput(self):
        """An explicit choice, never an automatic switch during a take."""
        if self._recording or self._busy or not self._prefs.mic_device:
            return False
        self._prefs.mic_device = None
        if self._settings_wc is not None:
            self._settings_wc.refreshInputSelection()
        return True

    @objc.python_method
    def inputSelectionChanged(self):
        self._status_bar.setMicDisplay_(selected_name(self._prefs.mic_device))
        self._status_bar.setInputIssue_(None)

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
            self._ducker.start()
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
        self._last_dictation_target = None
        self._reset_learning()
        if not self._recording and not self._busy:
            self._overlay.dismiss()

    @objc.python_method
    def _keep_sample(self, take, text, writing):
        """Beta, opt-in: keep this take unless a password could be involved."""
        try:
            app = writing.app if writing else ""
            if (not self._sample_ok or not writing or writing.expanded
                    or not samples.allowed(self._prefs, app) or samples.secure_input()):
                return
            self._samples.add(transcriber.resample(*take), text, app, self._prefs.model_id)
        except Exception as e:
            NSLog(f"Scrivo: sample not kept ({type(e).__name__})")

    def _start_recording(self, quiet=False):
        """Called with _lock held. quiet=True skips the start sound and the
        overlay; revealRecordingPTT shows them later."""
        if permissions.microphone() != Mic.ALLOWED:
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "showInputIssue:", "mic_off", False)
            return
        self._recording = True
        self._watch.cancel()
        if self._pending is not None:
            self._pending = None
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "syncClickMonitor:", None, False)
        # AX calls to a slow editor must not block microphone start or key-up.
        self._focus = RecordingFocus()
        # An app Scrivo may not control gets no editor reads, click
        # monitoring, or synthetic events. Keep the result for explicit copy.
        try:
            front = NSWorkspace.sharedWorkspace().frontmostApplication()
            bundle_id = str(front.bundleIdentifier() or "") if front else ""
            self._manual_copy = not (bundle_id and permissions.can_control(bundle_id))
        except Exception:
            bundle_id = ""
            self._manual_copy = True
        if not self._manual_copy:
            self._focus.start()
        self._sample_ok = (not self._manual_copy and samples.allowed(self._prefs, bundle_id)
                           and not samples.secure_input())
        self._cancel_idle_timer()
        self._reload_model_in_background()
        if not quiet:
            self._ducker.start()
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
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "updateMicDisplay:", self._recorder.last_device_name, False)
        except RuntimeError as e:
            self._ducker.stop()
            self._focus.stop()
            self._recording = False
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "updateMicDisplay:", selected_name(self._prefs.mic_device), False)
            issue = ("mic_busy" if isinstance(e, InputBusy) else
                     "no_signal" if isinstance(e, NoInput) else "start_error")
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "showInputIssue:", issue, False
            )
            return

        # Start transcribing what is being said right away, so that only the
        # last second or two is left to do when the key is released.
        try:
            self._writing = WritingSession(self._prefs, bundle_id)
        except Exception:
            self._writing = None
        self._live = transcriber.LiveTranscription(
            self._writing or self._prefs, self._recorder.snapshot, seconds=self._recorder.seconds)
        self._live.start()

    def _discard_recording(self):
        """Stop the microphone and throw the take away (stray tap, cancel)."""
        self._ducker.stop()
        self._focus.stop()
        self._writing = None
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
        self._ducker.stop()
        self._focus.stop()
        self._recording = False
        self._busy = True
        # Remember a click even if the last ASR pass hasn't finished yet.
        seconds = self._prefs.click_paste_seconds
        if not self._manual_copy and seconds and self._focus.origin is not None:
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
        """Keep only the peak and duration in the diagnostic log."""
        peak = self._recorder.last_peak_level
        seconds = len(take[0]) / take[1] if take else 0.0
        # The device name can identify the user; keep it out of the system log.
        NSLog(f"Scrivo recording: peak_level={peak:.3f} seconds={seconds:.2f}")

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
            log_dir = timing_log.LOG_DIR
            os.makedirs(log_dir, exist_ok=True)
            write_wav(os.path.join(log_dir, name), take[0], take[1])
        except Exception as e:
            NSLog(f"Scrivo: could not save {name}: {e}")

    @objc.typedSelector(b"v@:@")
    def updateMicDisplay_(self, device_name):
        self._status_bar.setMicDisplay_(device_name)

    def _transcribe_and_paste(self, live, stopped_at: float):
        take = None
        writing, self._writing = self._writing, None
        try:
            take = self._recorder.finish()
            capture = self._recorder.capture_stats()
            # Core Audio can return a running stream with no callbacks, or
            # valid blocks containing only zeros. Neither is a usable take.
            # Do not discard soft speech based on a volume threshold.
            if take is None or self._recorder.last_peak_level == 0:
                if live is not None:
                    live.cancel()
                self._log_recording_diagnostics(take)
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "showInputIssue:", "no_signal" if take is None else "no_sound", False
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
                    transcriber.resample(*take), writing or self._prefs
                )
            transcribed = time.monotonic()

            def pasted():
                self._last_dictation_text = text
                self._log_timing(stopped_at, started, model_wait_ms, transcribed, capture)
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "transcriptionComplete:", text, False
                )

            if text:
                self._recent_protected = not writing or writing.expanded or writing.protected
                self._recent.entries.appendleft(text)
                self._last_dictation_text = None
                if self._manual_copy:
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "holdDictation:", text, False)
                else:
                    self._deliver(text, self._focus.result(), pasted)
                # origin is None for password fields and unreadable windows.
                if self._sample_ok and self._focus.origin is not None:
                    threading.Thread(target=self._keep_sample, args=(take, text, writing),
                                     daemon=True).start()
            else:
                if self._recorder.last_block_time and stopped_at - self._recorder.last_block_time > 1.5:
                    issue = "disconnected"
                else:
                    issue = "quiet" if self._recorder.last_peak_level < 0.004 else "no_speech"
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "showInputIssue:", issue, False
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
        delivered = [target]

        def safe():
            current = capture(require_editor=True) if tap else capture()
            if tap and (current is None or not current.editable):
                return False
            ok = (target is not None and target.matches(current, explicit=explicit)
                  and permissions.can_control(current.bundle_id))
            if ok and current is not None and current.field is not None:
                delivered[0] = current
            return ok

        def posted():
            try:
                self._remember_delivery(text, delivered[0], retry=tap)
            finally:
                pasted()

        if not safe() or not paste_and_restore(text, after_paste=posted, guard=safe):
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "holdDictation:", text, False
            )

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
                    and self._pending is pending and sequence == pending.sequence
                    and permissions.can_control(current.bundle_id))

        try:
            if safe() and paste_and_restore(pending.text, guard=safe):
                timing_log.append("click_paste=posted")
                self._remember_delivery(pending.text, target)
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
            hint = t("overlay.click_to_paste", seconds=seconds)
        else:
            self._cancel_pending()
            if self._prefs.recording_mode == "hold" and not self._manual_copy:
                key = format_shortcut(self._prefs.ptt_hotkey_keycode, self._prefs.ptt_hotkey_modifiers)
                hint = t("overlay.tap_to_retry", hotkey=key)
            else:
                hint = t("overlay.copy_from_recent")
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
                writing_ms=stats.get("writing_ms"),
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
        self._status_bar.setInputIssue_(None)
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
    def showInputIssue_(self, issue):
        self._status_bar.setInputIssue_(issue)
        self.showErrorUI_(label(str(issue)))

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
        self._show_card()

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

    # --- Local writing tools ---

    @objc.python_method
    def _remember_delivery(self, text, target, *, retry=False):
        self._last_dictation_target = target
        self._last_dictation_text = text
        self._last_protected = self._recent_protected
        if not retry and not self._last_protected and self._prefs.auto_learn_enabled:
            generation = self._learning_generation
            def on_edit(before, after):
                if generation != self._learning_generation or not self._prefs.auto_learn_enabled:
                    return
                offers = self._corrections.observe(before, after, known=[
                    e["source" if e["kind"] == "word" else "target"]
                    for e in self._prefs.dictionary_entries if e["kind"] != "snippet"])
                NSOperationQueue.mainQueue().addOperationWithBlock_(
                    lambda: self._learned(offers, generation))
            try:
                self._watch.start(target, text, on_edit)
            except Exception:
                # An optional AX observer must never invalidate a successful paste.
                self._watch.cancel()

    @objc.python_method
    def _learned(self, offers, generation):
        if generation != self._learning_generation or not self._prefs.auto_learn_enabled:
            return
        for pair in offers:
            self._offer_correction(pair, generation)
        self._save_learning()
        self._card_due = self._card_due or bool(offers)
        self._show_card()

    @objc.python_method
    def _show_card(self):
        """Dictating again right after a fix is common. Wait for that take."""
        if (self._card_due and self._suggestions
                and not (self._busy or self._recording or self._pending)):
            self._card_due = False
            self._overlay.suggest(self._suggestions[0])

    @objc.python_method
    def _save_learning(self):
        try:
            self._prefs.learning_state = dict(
                self._corrections.state(), offers=[list(p) for p in self._suggestions])
        except OSError:
            pass  # A locked Keychain only means the count starts again next time.

    @objc.python_method
    def _restore_learning(self):
        state = self._prefs.learning_state if self._prefs.auto_learn_enabled else None
        if not isinstance(state, dict):
            return
        self._corrections.restore(state)
        for pair in state.get("offers") or ():
            if isinstance(pair, list) and len(pair) == 2 and all(isinstance(x, str) for x in pair):
                self._offer_correction(tuple(pair), self._learning_generation)

    @objc.python_method
    def _suggestion_answered(self, accepted):
        """The card shows the first suggestion. Continue with the next one."""
        if self._suggestions:
            self._decide_correction(self._suggestions[0], accepted)
            if self._suggestions and not (self._busy or self._recording):
                self._overlay.suggest(self._suggestions[0])

    @objc.python_method
    def _reset_learning(self):
        self._learning_generation += 1
        self._watch.cancel()
        self._corrections.clear()
        if self._suggestions:
            self._suggestions.clear()
            self._status_bar.show_suggestion(None)
            self._overlay.hide_suggestion()
        self._prefs.learning_state = None

    def writingSettingsChanged(self):
        if not self._prefs.auto_learn_enabled:
            self._reset_learning()

    @objc.python_method
    def _offer_correction(self, pair, generation):
        if generation != self._learning_generation or not self._prefs.auto_learn_enabled:
            return
        if self._has_entry(pair):
            return
        if pair not in self._suggestions and len(self._suggestions) < 8:
            self._suggestions.append(pair)
        self._status_bar.show_suggestion(self._suggestions[0])

    @objc.python_method
    def _has_entry(self, pair):
        """("", word) proposes a word; anything else proposes a replacement."""
        source, target = (s.casefold() for s in pair)
        if source:
            return any(e["kind"] == "replacement" and e["source"].casefold() == source
                       for e in self._prefs.dictionary_entries)
        return any(e["source" if e["kind"] == "word" else "target"].casefold() == target
                   for e in self._prefs.dictionary_entries if e["kind"] != "snippet")

    @objc.python_method
    def _add_entry(self, kind, source, target="", origin="manual"):
        try:
            entries = self._prefs.dictionary_entries
            entries.append(make_entry(kind, source, target, origin))
            self._prefs.dictionary_entries = entries
        except (ValueError, OSError) as error:
            alert = NSAlert.alloc().init()
            if getattr(self._prefs, "dictionary_unavailable", False):
                alert.setMessageText_(w("dict.locked"))
            else:
                alert.setMessageText_(w("err.save" if isinstance(error, OSError) else "err.invalid"))
            alert.runModal()
            return False
        if self._settings_wc is not None:
            self._settings_wc.refreshWritingSettings()
        return True

    @objc.typedSelector(b"v@:@")
    def approveCorrection_(self, sender):
        self._overlay.hide_suggestion()
        self._decide_correction(tuple(sender.representedObject()), True)

    @objc.typedSelector(b"v@:@")
    def dismissCorrection_(self, sender):
        self._overlay.hide_suggestion()
        self._decide_correction(tuple(sender.representedObject()), False)

    @objc.python_method
    def _decide_correction(self, pair, accepted):
        if pair not in self._suggestions or not self._prefs.auto_learn_enabled:
            return
        if accepted and not self._has_entry(pair):
            entry = ("replacement", *pair) if pair[0] else ("word", pair[1])
            if not self._add_entry(*entry, origin="learned"):
                return
        self._corrections.dismiss(*pair)
        self._remove_suggestion(pair)
        self._save_learning()

    @objc.python_method
    def _remove_suggestion(self, pair):
        self._suggestions.remove(pair)
        self._status_bar.show_suggestion(self._suggestions[0] if self._suggestions else None)

    def applicationWillTerminate_(self, _notification):
        self._ducker.close()
        self._watch.cancel()
        try:
            self._prefs.flush_usage()
        except (OSError, ValueError):
            pass

    # --- Update check ---

    def checkForUpdates(self):
        """Called from menu bar item click."""
        if IS_BETA:
            return
        if not self._updater.check_for_updates():
            self._open_external_url(updater.REPOSITORY_RELEASES_URL)

    def autoUpdateCheckEnabled(self) -> bool | None:
        """Return Sparkle's automatic-check setting if Sparkle is available."""
        if IS_BETA:
            return False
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
        if self._onboarding_wc is not None and self._onboarding_wc._permissions_only:
            self._onboarding_wc.show()
            return
        from scrivo.settings import SettingsWindowController
        if self._settings_wc is None:
            self._settings_wc = SettingsWindowController.alloc().initWithPreferences_(self._prefs)
        self._settings_wc.showWindow_(None)
        self._settings_wc.window().makeKeyAndOrderFront_(None)
        NSApp.activateIgnoringOtherApps_(True)

    @objc.python_method
    def showTour(self):
        """The tour again, for someone who is already set up."""
        if self._onboarding_wc is not None:
            self._onboarding_wc.show()
            return
        if self._tour_wc is not None:
            self._tour_wc.show()
            return
        self._tour_wc = (
            OnboardingWindowController.alloc()
            .initWithPreferences_statusBar_onComplete_(
                self._prefs, self._status_bar, self._tour_closed)
        )
        self._tour_wc.show_replay()

    def _tour_closed(self):
        self._tour_wc = None
        if self._settings_wc is not None:
            self._settings_wc.refreshShortcuts()
            if self._settings_wc.window().isVisible():
                self._settings_wc.window().makeKeyAndOrderFront_(None)
                NSApp.activateIgnoringOtherApps_(True)

    @objc.python_method
    def showSetupTab(self, tab):
        if self._onboarding_wc is not None:
            wizard = self._onboarding_wc
            wizard.show()
            if tab == "audio" and not wizard._finished:
                wizard.showMicTest()
            return
        self.openSettings()
        self._settings_wc._select_tab(tab, animate=False)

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

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)

    if install_disk.outside_applications(install_disk.packaged_app_bundle_path()):
        from scrivo.locales import resolve_system_locale, set_locale
        set_locale(resolve_system_locale())
        install_disk.offer()
        return

    # Single-instance check: exit immediately if already running
    from AppKit import NSRunningApplication
    running = NSRunningApplication.runningApplicationsWithBundleIdentifier_(
        APP_BUNDLE_IDENTIFIER
    )
    my_pid = os.getpid()
    for r in running:
        if r.processIdentifier() != my_pid:
            sys.exit(0)

    if IS_BETA and NSRunningApplication.runningApplicationsWithBundleIdentifier_(STABLE_BUNDLE_IDENTIFIER):
        # Avoid two global hotkey taps and two dictations. Do not quit a
        # running production app on the user's behalf.
        from scrivo.locales import resolve_system_locale, set_locale
        set_locale(resolve_system_locale())
        alert = NSAlert.alloc().init()
        alert.setMessageText_(APP_NAME)
        alert.setInformativeText_(w("beta.already_running"))
        app.activateIgnoringOtherApps_(True)
        alert.runModal()
        if NSRunningApplication.runningApplicationsWithBundleIdentifier_(STABLE_BUNDLE_IDENTIFIER):
            return

    delegate = AppDelegate.alloc().init()
    app.setDelegate_(delegate)
    app.run()


if __name__ == "__main__":
    main()
