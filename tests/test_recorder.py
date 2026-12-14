"""Tests for recorder module."""

import unittest
from unittest.mock import MagicMock, patch

import numpy as np

from scrivo.recorder import Recorder


class TestRecorder(unittest.TestCase):
    def test_start_uses_device_default_samplerate(self):
        preferred_device = MagicMock(index=7, default_samplerate=48000)
        stream = MagicMock()

        with (
            patch("scrivo.recorder.get_preferred_input_device", return_value=preferred_device),
            patch("scrivo.recorder.sd.InputStream", return_value=stream) as input_stream,
        ):
            recorder = Recorder()
            recorder.start(device="Core Audio::USB Mic")

        input_stream.assert_called_once_with(
            samplerate=48000,
            channels=1,
            dtype="int16",
            device=7,
            callback=recorder._callback,
        )
        stream.start.assert_called_once()

    def test_start_raises_when_no_usable_device_exists(self):
        with patch("scrivo.recorder.get_preferred_input_device", return_value=None):
            recorder = Recorder()
            with self.assertRaisesRegex(RuntimeError, "No usable microphone input device found"):
                recorder.start(device="missing")

    def test_start_refreshes_device_list_and_falls_back_after_unavailable_device(self):
        stale_device = MagicMock(index=7, default_samplerate=48000)
        default_device = MagicMock(index=5, default_samplerate=44100)
        stream = MagicMock()

        with (
            patch(
                "scrivo.recorder.get_preferred_input_device",
                side_effect=[stale_device, default_device],
            ),
            patch("scrivo.recorder.refresh_portaudio_device_list") as refresh_mock,
            patch(
                "scrivo.recorder.sd.InputStream",
                side_effect=[Exception("device unavailable"), stream],
            ) as input_stream,
        ):
            recorder = Recorder()
            recorder.start(device="Core Audio::USB Mic")

        refresh_mock.assert_called_once_with()
        self.assertEqual(input_stream.call_count, 2)
        _, second_kwargs = input_stream.call_args_list[1]
        self.assertEqual(second_kwargs["samplerate"], 44100)
        self.assertEqual(second_kwargs["device"], 5)
        stream.start.assert_called_once()

    def test_stop_writes_audio_with_actual_stream_samplerate(self):
        recorder = Recorder()
        recorder._frames = [np.array([[1], [2], [3]], dtype=np.int16)]
        recorder._stream_samplerate = 48000

        with (
            patch("scrivo.recorder.tempfile.mkstemp", return_value=(10, "/tmp/test.wav")),
            patch("scrivo.recorder.os.close"),
            patch("scrivo.recorder.sf.write") as write_mock,
        ):
            path = recorder.stop()

        self.assertEqual(path, "/tmp/test.wav")
        write_mock.assert_called_once()
        args = write_mock.call_args[0]
        self.assertEqual(args[0], "/tmp/test.wav")
        self.assertEqual(args[2], 48000)
        self.assertEqual(write_mock.call_args.kwargs["subtype"], "PCM_16")

    def test_snapshot_returns_everything_captured_so_far(self):
        recorder = Recorder()
        self.assertIsNone(recorder.snapshot())
        recorder._stream_samplerate = 44100
        recorder._frames = [
            np.array([[1], [2]], dtype=np.int16),
            np.array([[3]], dtype=np.int16),
        ]
        samples, rate = recorder.snapshot()
        self.assertEqual(samples.tolist(), [1, 2, 3])
        self.assertEqual(rate, 44100.0)

    def test_finish_returns_audio_and_closes_the_stream(self):
        recorder = Recorder()
        stream = MagicMock()
        recorder._stream = stream
        recorder._stream_samplerate = 48000
        recorder._frames = [np.array([[5], [6]], dtype=np.int16)]

        samples, rate = recorder.finish()
        recorder._join_closer()

        self.assertEqual(samples.tolist(), [5, 6])
        self.assertEqual(rate, 48000.0)
        stream.stop.assert_called_once()
        stream.close.assert_called_once()
        self.assertIsNone(recorder._stream)
        self.assertIsNotNone(recorder.last_close_ms)

    def test_finish_does_not_wait_for_a_slow_stream_shutdown(self):
        import threading
        import time

        recorder = Recorder()
        gate = threading.Event()
        stream = MagicMock()
        stream.stop.side_effect = lambda: gate.wait(5)
        recorder._stream = stream
        recorder._stream_samplerate = 48000
        recorder._frames = [np.array([[7]], dtype=np.int16)]

        started = time.monotonic()
        samples, _ = recorder.finish(wait=0.02)
        elapsed = time.monotonic() - started
        try:
            self.assertEqual(samples.tolist(), [7])
            self.assertLess(elapsed, 1.0)
            stream.close.assert_not_called()
        finally:
            gate.set()
        recorder._join_closer()
        stream.close.assert_called_once()

    def test_finish_with_nothing_recorded_returns_none(self):
        recorder = Recorder()
        self.assertIsNone(recorder.finish())

    def test_seconds_counts_captured_audio_without_copying(self):
        recorder = Recorder()
        self.assertEqual(recorder.seconds(), 0.0)
        recorder._stream_samplerate = 16000
        recorder._callback(np.zeros((8000, 1), dtype=np.int16), 8000, None, None)
        recorder._callback(np.zeros((4000, 1), dtype=np.int16), 4000, None, None)
        self.assertEqual(recorder.seconds(), 0.75)

    def test_capture_stats_report_dropped_input(self):
        from types import SimpleNamespace

        recorder = Recorder()
        recorder._stream_samplerate = 16000
        block = np.zeros((1600, 1), dtype=np.int16)  # 100 ms
        recorder._callback(block, 1600, SimpleNamespace(inputBufferAdcTime=10.0), None)
        recorder._callback(block, 1600, SimpleNamespace(inputBufferAdcTime=10.1), None)
        clean = recorder.capture_stats()
        self.assertEqual(clean["block_frames"], 1600)
        self.assertEqual(clean["overflows"], 0)
        self.assertAlmostEqual(clean["lost_ms"], 0.0, places=6)
        # The next block arrives 250 ms of audio time later: 150 ms went missing.
        recorder._callback(block, 1600, SimpleNamespace(inputBufferAdcTime=10.35), "overflow")
        dropped = recorder.capture_stats()
        self.assertEqual(dropped["overflows"], 1)
        self.assertAlmostEqual(dropped["lost_ms"], 150.0, places=6)

    def test_first_audio_block_records_the_start_latency(self):
        recorder = Recorder()
        self.assertIsNone(recorder.start_latency_ms)
        recorder._callback(np.zeros((4, 1), dtype=np.int16), 4, None, None)
        first = recorder.start_latency_ms
        self.assertIsNotNone(first)
        recorder._callback(np.zeros((4, 1), dtype=np.int16), 4, None, None)
        self.assertEqual(recorder.start_latency_ms, first)


if __name__ == "__main__":
    unittest.main()
