"""Short, user-initiated input checks. No samples are kept or transcribed."""

import math
import threading
import time

from scrivo import permissions
from scrivo.audio_devices import input_lease
from scrivo.permissions import Mic
from scrivo.recorder import InputBusy, NoInput, Recorder

DURATION = 8.0
STALE_AFTER = 1.5
QUIET_DELAY = 3.0


def input_result(recorder, now):
    """Describe signal level, never infer speech from volume alone."""
    if not recorder.last_block_time:
        return "no_blocks"
    if now - recorder.last_block_time > STALE_AFTER:
        return "disconnected"
    if recorder.last_peak_level <= 0.0001:
        return "silent"
    # About -48 dBFS sustained across multiple blocks. Ignore a single pop.
    return "heard" if recorder.signal_seconds >= 0.12 else "low"


def meter_fraction(rms):
    # A speech-level input barely registers on a linear 0..1 scale.
    if rms <= 0.0001:
        return 0.0
    return min(1.0, (20 * math.log10(rms) + 80) / 72)


def no_input_yet(recorder, elapsed, now):
    """Only warn about near-digital silence or stopped callbacks, not pauses."""
    return elapsed >= QUIET_DELAY and (
        recorder.last_peak_level <= 0.0001 or not recorder.last_block_time
        or now - recorder.last_block_time > STALE_AFTER)


class MicProbe:
    """One attempt, with an independent deadline even in a modal run loop."""

    def __init__(self, device):
        self.device = device
        self._recorder = Recorder(meter_only=True, lease=input_lease)
        self._stop = threading.Event()
        self.result = None
        self.level = 0.0
        self.deadline = None

    def start(self):
        threading.Thread(target=self._run, daemon=True, name="Scrivo input test").start()

    def stop(self):
        self._stop.set()

    @property
    def name(self):
        return self._recorder.last_device_name

    @property
    def fallback(self):
        return self._recorder.fallback

    def silent(self, now):
        return self.deadline is not None and no_input_yet(
            self._recorder, now + DURATION - self.deadline, now)

    def _level(self, rms):
        self.level = meter_fraction(rms)

    def _run(self):
        recorder = self._recorder
        result = "input_error"
        try:
            if self._stop.is_set():
                result = "stopped"
                return
            if permissions.microphone() != Mic.ALLOWED:
                result = "need_mic"
                return
            recorder.start(device=self.device, level_callback=self._level)
            start = time.monotonic()
            self.deadline = start + DURATION
            while not self._stop.wait(0.1):
                now = time.monotonic()
                if permissions.microphone() != Mic.ALLOWED:
                    result = "need_mic"
                    break
                if (now >= self.deadline
                        or (recorder.last_block_time and now - recorder.last_block_time > STALE_AFTER)
                        or (not recorder.last_block_time and now - start > QUIET_DELAY)):
                    result = input_result(recorder, now)
                    break
            else:
                result = input_result(recorder, time.monotonic()) if recorder.seconds() else "stopped"
        except InputBusy:
            result = "busy"
        except NoInput:
            result = "no_device"
        except Exception:
            result = "input_error"
        finally:
            recorder.finish()
            self.result = result

