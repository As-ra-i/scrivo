"""Synthetic audio only. No system permission changes or hardware input."""

import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from scrivo import audio_devices as devices, mic_probe, permissions
from scrivo.mic_probe import MicProbe, input_result, meter_fraction
from scrivo.permissions import Mic
from scrivo.recorder import InputBusy, Recorder

MIC = devices.AudioInputDevice("Core Audio::Mic", "Mic", "Mic", 2, "Core Audio", 16000)


class Routing(unittest.TestCase):
    def test_pair_from_sounddevice_is_respected_over_stale_host_default(self):
        class Pair:
            def __getitem__(self, i):
                return (2, 4)[i]

        with patch.object(devices.sd, "default", SimpleNamespace(device=Pair())), \
                patch.object(devices, "_query_hostapis") as hosts:
            self.assertEqual(devices._get_default_input_index(), 2)
            hosts.assert_not_called()

    def test_uses_current_route_only_when_default_or_connected_devices_changed(self):
        original = (b"a", b"ab")
        with (patch.object(devices, "_route", original),
              patch.object(devices, "_route_signature", return_value=original) as route,
              patch.object(devices, "_refresh_portaudio") as refresh):
            devices.refresh_changed_route()
            refresh.assert_not_called()
            route.return_value = (b"b", b"ab")
            devices.refresh_changed_route()
            devices.refresh_changed_route()
            refresh.assert_called_once()
            route.return_value = (b"b", b"bc")
            devices.refresh_changed_route()
            self.assertEqual(refresh.call_count, 2)
            route.return_value = None
            devices.refresh_changed_route()
            self.assertEqual(refresh.call_count, 2)

    def test_cannot_terminate_portaudio_while_a_recording_is_open(self):
        with devices.input_lease, patch.object(devices, "list_input_devices") as listing:
            self.assertIsNone(devices.scan_inputs())
            listing.assert_not_called()

    def test_lease_kept_until_driver_closes_even_if_stop_raises(self):
        gate = threading.Lock()
        event = threading.Event()
        stream = Mock()
        stream.stop.side_effect = OSError()
        stream.close.side_effect = lambda: event.wait(3)
        recorder = Recorder(lease=gate)
        with (patch("scrivo.recorder.get_preferred_input_device", return_value=MIC),
              patch("scrivo.recorder.sd.InputStream", return_value=stream)):
            recorder.start()
            recorder.finish(wait=0)
            try:
                self.assertTrue(gate.locked())
                with self.assertRaises(InputBusy):
                    Recorder(lease=gate, meter_only=True).start()
            finally:
                event.set()
                recorder._join_closer()
        self.assertFalse(gate.locked())
        stream.close.assert_called_once()

    def test_partial_start_closed_before_retry_and_errors_do_not_block_future_tests(self):
        gate = threading.Lock()
        first, second = Mock(), Mock()
        first.start.side_effect = OSError()
        second.start.side_effect = OSError()
        def refresh():
            first.close.assert_called_once()
        with (patch("scrivo.recorder.get_preferred_input_device", return_value=MIC),
              patch("scrivo.recorder.sd.InputStream", side_effect=[first, second]),
              patch("scrivo.recorder.refresh_portaudio_device_list", side_effect=refresh)):
            with self.assertRaises(RuntimeError):
                Recorder(lease=gate).start()
        second.close.assert_called_once()
        self.assertFalse(gate.locked())


class InputCheck(unittest.TestCase):
    def setUp(self):
        self.mic = self.enterContext(patch.object(permissions, "microphone", return_value=Mic.ALLOWED))
        self.preferred = self.enterContext(patch("scrivo.recorder.get_preferred_input_device",
                                                 return_value=MIC))
        self.stream = self.enterContext(patch("scrivo.recorder.sd.InputStream"))
        self.enterContext(patch("scrivo.recorder.refresh_portaudio_device_list"))
        self.write = self.enterContext(patch("scrivo.recorder.sf.write"))
        self.enterContext(patch.object(mic_probe, "DURATION", 0.01))

    def tearDown(self):
        self.write.assert_not_called()
        self.assertFalse(devices.input_lease.locked())

    def run_check(self, level, device=None):
        def start():
            callback = self.stream.call_args.kwargs["callback"]
            if level is not None:
                callback(np.full((3200, 1), level, dtype=np.int16), 3200, None, None)
        self.stream.return_value.start.side_effect = start
        probe = MicProbe(device)
        probe._run()
        probe._recorder._join_closer()
        self.assertEqual(probe._recorder._frames, [])
        self.assertIsNone(probe._recorder.snapshot())
        self.assertIsNone(probe._recorder.stop())
        return probe

    def test_meter_shows_normal_speech_and_is_bounded(self):
        self.assertEqual(meter_fraction(0), 0)
        self.assertGreater(meter_fraction(0.015), 0.4)
        self.assertEqual(meter_fraction(1), 1)
        self.assertGreater(meter_fraction(0.1), meter_fraction(0.01))

    def test_timer_ends_with_signal_not_saved_audio(self):
        probe = self.run_check(1250, MIC.device_id)
        self.assertEqual(probe.result, "heard")
        self.assertEqual(probe.name, MIC.name)
        self.assertFalse(probe.fallback)
        self.assertGreater(probe.level, 0)
        self.stream.return_value.close.assert_called_once()

    def test_distinguishes_silence_low_input_and_no_callbacks(self):
        for sample, expected in [(0, "silent"), (20, "low"), (None, "no_blocks")]:
            with self.subTest(expected=expected):
                probe = self.run_check(sample)
                self.assertEqual(probe.result, expected)

    def test_disappearance_of_a_device_and_sound_fallback(self):
        probe = self.run_check(640, "unplugged")
        self.assertTrue(probe.fallback)
        self.assertEqual(probe.result, "heard")
        self.assertEqual(input_result(probe._recorder, time.monotonic() + 3), "disconnected")
        self.preferred.return_value = None
        self.assertEqual(self.run_check(None).result, "no_device")

    def test_no_stream_without_consent_and_no_open_after_cancel(self):
        for state in (Mic.NEW, Mic.DENIED, Mic.RESTRICTED):
            self.mic.return_value = state
            self.assertEqual(self.run_check(500).result, "need_mic")
        self.mic.return_value = Mic.ALLOWED
        probe = MicProbe(None)
        probe.stop()
        probe._run()
        self.assertEqual(probe.result, "stopped")
        self.stream.assert_not_called()

    def test_revocation_during_test_releases_stream(self):
        self.mic.side_effect = (Mic.ALLOWED, Mic.DENIED)
        probe = self.run_check(600)
        self.assertEqual(probe.result, "need_mic")
        self.stream.return_value.close.assert_called_once()

    def test_failure_to_open_is_not_reported_as_silence(self):
        self.stream.side_effect = RuntimeError()
        self.assertEqual(self.run_check(0).result, "input_error")

