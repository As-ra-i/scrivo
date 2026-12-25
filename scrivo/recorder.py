"""Microphone recording using sounddevice."""

import os
import tempfile
import threading
import time
from typing import Callable

import numpy as np
import sounddevice as sd
import soundfile as sf

from scrivo.audio_devices import (
    get_preferred_input_device, refresh_changed_route, refresh_portaudio_device_list,
)
from scrivo.preferences import CHANNELS


def _compute_rms(data: np.ndarray) -> float:
    """Compute RMS level normalized to 0.0-1.0 range for int16 audio."""
    float_data = data.astype(np.float64)
    rms = np.sqrt(np.mean(float_data ** 2))
    return min(rms / 32768.0, 1.0)


class InputBusy(RuntimeError):
    pass


class NoInput(RuntimeError):
    pass


class Recorder:
    def __init__(self, *, meter_only=False, lease=None):
        self._meter_only = meter_only
        self._lease = lease
        self._frames: list[np.ndarray] = []
        self._stream = None
        self._stream_samplerate = None
        self._level_callback: Callable[[float], None] | None = None
        # Diagnostics for the last recording: which device was used and how
        # loud the capture was (peak RMS per chunk, 0.0-1.0).
        self.last_device_name: str | None = None
        self.last_peak_level: float = 0.0
        self.last_block_time = 0.0
        self.signal_seconds = 0.0
        self.fallback = False
        # Diagnostics for the timing log: how long the microphone took to
        # deliver its first block after start(), and how long the last
        # stream took to shut down.
        self.start_latency_ms: float | None = None
        self.last_close_ms: float | None = None
        self._start_requested_at = 0.0
        self._closer: threading.Thread | None = None
        self._n_samples = 0
        # Capture health of the current take (see capture_stats()).
        self._overflows = 0
        self._block_frames = 0
        self._first_adc = 0.0
        self._last_adc = 0.0
        self._last_frames = 0

    def start(self, device=None, level_callback=None):
        """Start recording from the specified microphone.

        Args:
            device: Saved device identifier or None for the system default.
            level_callback: Called with RMS level (0.0-1.0) per audio chunk.
        """
        self._join_closer()
        if self._stream is not None:
            raise InputBusy()
        if self._lease is not None and not self._lease.acquire(timeout=0.25):
            raise InputBusy()
        try:
            self._begin(device, level_callback)
        except BaseException:
            if self._lease is not None:
                self._lease.release()
            raise

    def _begin(self, device, level_callback):
        self._frames = []
        self._stream_samplerate = None
        self._level_callback = level_callback
        self.last_device_name = None
        self.last_peak_level = 0.0
        self.last_block_time = self.signal_seconds = 0.0
        self.fallback = False
        self.start_latency_ms = None
        self._n_samples = 0
        self._overflows = 0
        self._block_frames = 0
        self._first_adc = self._last_adc = 0.0
        self._last_frames = 0
        self._start_requested_at = time.monotonic()

        last_error = None
        for refresh in (False, True):
            try:
                if refresh:
                    refresh_portaudio_device_list()
                else:
                    refresh_changed_route()
                preferred_device = get_preferred_input_device(device)
                if preferred_device is None:
                    continue
                self._stream_samplerate = preferred_device.default_samplerate
                self._stream = sd.InputStream(
                    samplerate=self._stream_samplerate,
                    channels=CHANNELS,
                    dtype="int16",
                    device=preferred_device.index,
                    callback=self._callback,
                )
                self._stream.start()
                self.last_device_name = preferred_device.name
                self.fallback = bool(device and device not in (
                    preferred_device.name, preferred_device.device_id))
                return
            except Exception as exc:
                last_error = exc
                if self._stream is not None:
                    self._close(self._stream)
                self._stream = None
                self._stream_samplerate = None
                self._frames = []
                self._n_samples = 0
                self._overflows = self._block_frames = self._last_frames = 0
                self._first_adc = self._last_adc = 0.0
                self.last_block_time = self.last_peak_level = self.signal_seconds = 0.0
                self.start_latency_ms = None

        if last_error is None:
            raise NoInput("No usable microphone input device found")
        raise RuntimeError("No usable microphone input device found") from last_error

    @staticmethod
    def _close(stream):
        try:
            stream.stop()
        except Exception:
            pass
        try:
            stream.close()
        except Exception:
            pass

    def _callback(self, indata, frames, time_info, status):
        if not len(indata):
            return
        self.last_block_time = time.monotonic()
        if self.start_latency_ms is None:
            self.start_latency_ms = (self.last_block_time - self._start_requested_at) * 1000
        if not self._meter_only:
            self._frames.append(indata.copy())
        self._n_samples += len(indata)
        # Health: this callback runs on the audio thread but needs the Python
        # interpreter lock, so anything in the app that holds the lock for
        # longer than a buffer can make CoreAudio skip input.
        if status:
            self._overflows += 1
        adc = getattr(time_info, "inputBufferAdcTime", 0.0) or 0.0
        if not self._first_adc:
            self._first_adc = adc
            self._block_frames = len(indata)
        self._last_adc = adc
        self._last_frames = len(indata)
        level = _compute_rms(indata)
        if level >= 0.004 and self._stream_samplerate:
            self.signal_seconds += len(indata) / self._stream_samplerate
        if level > self.last_peak_level:
            self.last_peak_level = level
        if self._level_callback is not None:
            self._level_callback(level)

    def capture_stats(self) -> dict:
        """How cleanly the current take was captured.

        `lost_ms` compares the audio clock of the first and last block with
        the number of samples delivered in between; anything above a few ms
        means input was dropped.
        """
        stats = {"block_frames": self._block_frames, "overflows": self._overflows}
        if self._first_adc and self._last_adc and self._stream_samplerate:
            spanned = self._last_adc - self._first_adc
            delivered = (self._n_samples - self._last_frames) / float(self._stream_samplerate)
            stats["lost_ms"] = (spanned - delivered) * 1000
        return stats

    def seconds(self) -> float:
        """How much audio has been captured so far (cheap; no copying)."""
        if not self._stream_samplerate:
            return 0.0
        return self._n_samples / float(self._stream_samplerate)

    def snapshot(self) -> tuple[np.ndarray, float] | None:
        """Everything captured so far as (mono int16 samples, sample rate).

        Safe to call while recording: the audio callback only ever appends.
        """
        frames = list(self._frames)
        if not frames or not self._stream_samplerate:
            return None
        return np.concatenate(frames, axis=0).reshape(-1), float(self._stream_samplerate)

    def finish(self, wait: float = 0.04) -> tuple[np.ndarray, float] | None:
        """Stop recording and return the audio without touching the disk.

        Shutting a CoreAudio stream down can take longer than everything else
        between key release and the start of transcription, so it runs on its
        own thread. The audio is taken once the stream has stopped, or after
        `wait` seconds, whichever comes first: by then every block recorded
        before the key was released has been delivered.
        """
        stream, self._stream = self._stream, None
        self._level_callback = None
        if stream is not None:
            started = time.monotonic()

            def close():
                try:
                    self._close(stream)
                finally:
                    if self._lease is not None:
                        self._lease.release()
                self.last_close_ms = (time.monotonic() - started) * 1000

            self._closer = threading.Thread(target=close, daemon=True)
            self._closer.start()
            self._closer.join(wait)
        return self.snapshot()

    def _join_closer(self):
        closer, self._closer = self._closer, None
        if closer is not None:
            closer.join(2.0)

    def stop(self) -> str | None:
        """Stop recording and return path to the raw WAV file."""
        self._join_closer()
        if self._stream is not None:
            self._close(self._stream)
            self._stream = None
            if self._lease is not None:
                self._lease.release()

        self._level_callback = None

        if not self._frames:
            return None

        audio = np.concatenate(self._frames, axis=0)
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        sf.write(path, audio, self._stream_samplerate, subtype="PCM_16")
        return path


def write_wav(path: str, samples: np.ndarray, samplerate: float) -> None:
    """Save mono int16 samples as a WAV file."""
    sf.write(path, samples, int(samplerate), subtype="PCM_16")
