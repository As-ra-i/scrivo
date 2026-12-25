"""Regression coverage for a connected but unworn headset and menu-only capture."""

import time
import unittest
from collections import deque
from types import SimpleNamespace
from unittest.mock import Mock, patch

import AppKit
import numpy as np

from scrivo import locales, main, mic_card, overlay, permissions, status_bar
from scrivo.audio_devices import AudioInputDevice
from scrivo.permissions import Mic, label
from tests.test_writing_preferences import MemoryPreferences, MemoryKey


def device(index, name):
    return AudioInputDevice("Core Audio::" + name, name, name, index, "Core Audio", 48000)


BUILTIN = device(0, "Built-in Mic")
HEADSET = device(1, "Wireless Headset")


class AudioRecovery(unittest.TestCase):
    def setUp(self):
        self.addCleanup(locales.set_locale, locales.get_locale())
        locales.set_locale("ko")
        self.prefs = MemoryPreferences(MemoryKey(), {
            "mic_device": HEADSET.device_id, "idle_unload_minutes": 0})
        self.enterContext(patch.object(main, "Preferences", return_value=self.prefs))
        self.enterContext(patch.object(main.updater, "SparkleUpdater"))
        self.enterContext(patch.object(permissions, "microphone", return_value=Mic.ALLOWED))
        self.enterContext(patch.object(main.sounds, "play"))
        self.enterContext(patch.object(main.transcriber, "is_model_loaded", return_value=True))
        self.app = main.AppDelegate.alloc().init()
        self.app._overlay = Mock()
        self.app._recent = SimpleNamespace(entries=deque(maxlen=10))
        self.app._recorder = Mock(last_device_name=HEADSET.name)

    def menu(self):
        with patch.object(status_bar, "NSStatusBar"):
            menu = status_bar.StatusBarController.alloc().initWithDelegate_(self.app)
            self.app._status_bar = menu
            return menu

    def test_problem_reveals_active_device_and_one_click_switch_but_never_records(self):
        menu = self.menu()
        self.assertTrue(menu._switch_input.isHidden())
        menu.setMicDisplay_(HEADSET.name)
        self.app.showInputIssue_("no_sound")
        self.assertEqual(menu._status_menu_item.title(), label("no_sound"))
        self.assertEqual(menu._status_menu_item.subtitle(), HEADSET.name)
        self.assertFalse(menu._switch_input.isHidden())
        self.assertEqual(self.prefs.mic_device, HEADSET.device_id)
        menu.useDefault_(None)
        self.assertIsNone(self.prefs.mic_device)
        self.assertTrue(menu._switch_input.isHidden())
        self.assertEqual(menu._status_menu_item.title(), label("using_default"))
        self.app._recorder.start.assert_not_called()
        self.app.showInputIssue_("no_signal")
        self.assertTrue(menu._switch_input.isHidden())

    def test_no_unintended_input_change_for_recognition_errors_or_during_recording(self):
        menu = self.menu()
        for issue in ("no_speech", "mic_off", "mic_busy"):
            self.app.showInputIssue_(issue)
            self.assertTrue(menu._switch_input.isHidden())
            menu.useDefault_(None)
            self.assertEqual(self.prefs.mic_device, HEADSET.device_id)
        self.app.showInputIssue_("quiet")
        self.assertFalse(menu._switch_input.isHidden())
        self.app._recording = True
        menu.setStatus_("recording")
        self.assertTrue(menu._switch_input.isHidden())
        menu.useDefault_(None)
        self.assertEqual(self.prefs.mic_device, HEADSET.device_id)

    def test_pinned_device_on_card_and_switch_after_silence(self):
        card = mic_card.MicrophoneCard.alloc().init().build(self.prefs, 344)
        card._visible = True
        card._access = Mic.ALLOWED
        card._apply([BUILTIN, HEADSET], BUILTIN)
        self.assertEqual(card.popup.titleOfSelectedItem(), HEADSET.name)
        self.assertEqual(card.popup.indexOfSelectedItem(), 3)
        self.assertIn(HEADSET.name, card.actual.stringValue())
        with patch.object(mic_card, "MicProbe") as probe:
            self.addCleanup(card.hide)
            card.testClicked_(None)
            probe.assert_called_once_with(HEADSET.device_id)
            probe.return_value.name = HEADSET.name
            probe.return_value.fallback = False
            probe.return_value.result = "silent"
            card.tick_(card._timer)
            self.assertIn(label("switch_default"), card.sound.attributedTitle().string())
            card.soundClicked_(None)
            self.assertIsNone(self.prefs.mic_device)
            self.assertIn(BUILTIN.name, card.actual.stringValue())
            self.assertEqual(card.popup.indexOfSelectedItem(), 0)
            self.assertIsNone(card.probe)
            probe.return_value.start.assert_called_once()
            self.assertEqual(card.message.stringValue(), label("using_default"))

    def test_detached_device_marked_unavailable_and_selection_retained(self):
        card = mic_card.MicrophoneCard.alloc().init().build(self.prefs)
        card._apply([BUILTIN], BUILTIN)
        self.assertIn(label("offline"), card.popup.titleOfSelectedItem())
        self.assertIn(BUILTIN.name, card.actual.stringValue())
        self.assertEqual(self.prefs.mic_device, HEADSET.device_id)
        card._apply([BUILTIN, HEADSET], BUILTIN)
        self.assertEqual(card.popup.titleOfSelectedItem(), HEADSET.name)

    def test_live_no_input_hint_is_not_transcribed_and_clears_when_signal_returns(self):
        oc = overlay.OverlayController.alloc().init()
        self.addCleanup(oc.dismiss)
        oc.input_meter = SimpleNamespace(last_device_name=HEADSET.name, last_block_time=10,
                                         last_peak_level=0.0)
        oc._update_input_hint(2.99, 10)
        self.assertIsNone(oc._input_hint)
        oc._update_input_hint(3, 10)
        self.assertEqual(oc._caption.text, "")
        self.assertIn(HEADSET.name, oc._caption.focus_hint.stringValue())
        self.assertTrue(oc._caption.panel.ignoresMouseEvents())
        oc.input_meter.last_peak_level = .001
        oc._update_input_hint(4, 10)
        self.assertIsNone(oc._input_hint)
        self.assertFalse(oc._caption.panel.isVisible())
        self.assertEqual(overlay.waveform_level(0), 0)
        self.assertGreater(overlay.waveform_level(.001), 0)
        self.assertLess(overlay.waveform_level(.001), overlay.waveform_level(.02))

    def test_app_without_access_is_never_read_or_automatically_pastes(self):
        self.menu()
        app = self.app
        app._recorder.last_peak_level = .01
        app._recorder.finish.return_value = (np.ones(16000, dtype=np.int16), 16000)
        with (patch.object(main, "NSWorkspace") as workspace,
              patch.object(main, "RecordingFocus") as focus,
              patch.object(permissions, "can_control", return_value=False),
              patch.object(main, "capture") as capture,
              patch.object(main, "paste_and_restore") as paste,
              patch.object(main.transcriber, "LiveTranscription") as model):
            app._start_recording(quiet=True)
            app._recorder.start.assert_called_once()
            self.assertEqual(app._recorder.start.call_args.kwargs["device"], HEADSET.device_id)
            model.return_value.finish.return_value = "테스트 문장입니다."
            app._transcribe_and_paste(app._live, time.monotonic())
            self.assertEqual(list(app._recent.entries), ["테스트 문장입니다."])
            focus.return_value.start.assert_not_called()
            capture.assert_not_called()
            paste.assert_not_called()

    def test_empty_input_skips_recognition_but_does_not_forget_pinned_device(self):
        self.menu()
        app = self.app
        app._recorder.last_peak_level = 0
        for take in [None, (np.zeros(48000, dtype=np.int16), 48000)]:
            app._recorder.finish.return_value = take
            live = Mock()
            app._transcribe_and_paste(live, time.monotonic())
            live.cancel.assert_called_once()
            live.finish.assert_not_called()
            self.assertFalse(app._recent.entries)
            self.assertEqual(self.prefs.mic_device, HEADSET.device_id)

