"""Lower what the Mac is playing while someone dictates, then put it back.

Only the volume of the current output is touched, and only when another app is
audible. Nothing is lowered during a call, on an output without a volume
control, or when it's already quiet. A volume changed by hand meanwhile wins.
"""

import json
import os
import struct
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import CoreAudio as ca
import objc
from Foundation import NSLog, NSUserDefaults

LEVEL = 0.3       # of the volume in use
QUIET = 0.08      # already quiet enough
FADE = 0.25
STEP = 0.025
_KEY = "duck_restore"
_VOLUME = int.from_bytes(b"vmvc", "big")  # what the volume keys control


def _address(selector, scope=ca.kAudioObjectPropertyScopeGlobal):
    return ca.AudioObjectPropertyAddress(selector, scope, ca.kAudioObjectPropertyElementMain)


class Output:
    """The few Core Audio calls this needs. None means "can't tell"."""

    def _read(self, obj, selector, scope=ca.kAudioObjectPropertyScopeGlobal):
        try:
            where = _address(selector, scope)
            status, size = ca.AudioObjectGetPropertyDataSize(obj, where, 0, b"", None)
            if status or not 0 < size <= 65536:
                return None
            status, length, data = ca.AudioObjectGetPropertyData(obj, where, 0, b"", size, None)
            return None if status else bytes(data[:length])
        except (AttributeError, TypeError, ValueError, OSError):
            return None

    def _number(self, *args, kind="I"):
        data = self._read(*args)
        return struct.unpack(kind, data)[0] if data and len(data) == 4 else None

    def device(self):
        return self._number(ca.kAudioObjectSystemObject,
                            ca.kAudioHardwarePropertyDefaultOutputDevice) or None

    def _text(self, obj, selector):
        data = self._read(obj, selector)
        if not data or len(data) != 8:
            return None
        pointer = struct.unpack("P", data)[0]
        # The caller owns the returned string; bridging retains it once more.
        return str(objc.objc_object(c_void_p=pointer)) if pointer else None

    def uid(self, device):
        return self._text(device, ca.kAudioDevicePropertyDeviceUID)

    def find(self, uid):
        data = self._read(ca.kAudioObjectSystemObject, ca.kAudioHardwarePropertyDevices) or b""
        return next((d for (d,) in struct.iter_unpack("I", data) if self.uid(d) == uid), None)

    def muted(self, device):
        return bool(self._number(device, ca.kAudioDevicePropertyMute,
                                 ca.kAudioDevicePropertyScopeOutput))

    def volume(self, device):
        return self._number(device, _VOLUME, ca.kAudioDevicePropertyScopeOutput, kind="f")

    def set_volume(self, device, value):
        """The level the device settled on (some have coarse steps), or None."""
        try:
            status = ca.AudioObjectSetPropertyData(
                device, _address(_VOLUME, ca.kAudioDevicePropertyScopeOutput),
                0, b"", 4, struct.pack("f", value))
        except (TypeError, ValueError, OSError):
            return None
        return None if status else self.volume(device)

    def _loopback(self, process):
        """It records from virtual devices only: it passes the Mac's own sound on."""
        data = self._read(process, ca.kAudioProcessPropertyDevices,
                          ca.kAudioObjectPropertyScopeInput) or b""
        return bool(data) and all(
            self._number(device, ca.kAudioDevicePropertyTransportType)
            == ca.kAudioDeviceTransportTypeVirtual
            for (device,) in struct.iter_unpack("I", data))

    def music(self):
        """Another app is playing and nobody is on a call."""
        data = self._read(ca.kAudioObjectSystemObject,
                          ca.kAudioHardwarePropertyProcessObjectList) or b""
        playing = False
        for (process,) in struct.iter_unpack("I", data):
            if (not self._number(process, ca.kAudioProcessPropertyIsRunningOutput)
                    or self._number(process, ca.kAudioProcessPropertyPID, kind="i") == os.getpid()):
                continue
            if self._number(process, ca.kAudioProcessPropertyIsRunningInput):
                if self._loopback(process):
                    continue  # neither a call nor a sound of its own
                return False
            playing = True
        return playing


class Ducker:
    def __init__(self, enabled, output=None, defaults=None, sleep=time.sleep, clock=time.monotonic):
        self._enabled = enabled
        self._output = output or Output()
        self._defaults = NSUserDefaults.standardUserDefaults() if defaults is None else defaults
        self._sleep = sleep
        self._clock = clock
        self._want = False
        self._held = None  # (device, volume to return to)
        self._last = 0.0
        self._lock = threading.Lock()
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="duck")

    # Both return at once: they are called while a recording starts or stops.
    def start(self):
        self._want = True
        self._worker.submit(self._sync)

    def stop(self):
        self._want = False
        self._worker.submit(self._sync)

    def recover(self):
        """Undo a lowered volume left behind by a crash or a power cut."""
        self._worker.submit(self._recover)

    def close(self):
        """Quitting: put the volume back before the process ends."""
        self._want = False
        self._worker.shutdown(wait=False, cancel_futures=True)
        self._sync(fade=False)

    def _sync(self, fade=True):
        with self._lock:
            try:
                if self._want:
                    self._lower()
                elif self._held:
                    self._restore(fade)
            except Exception as e:
                NSLog(f"Scrivo: volume left alone ({type(e).__name__})")

    def _lower(self):
        out = self._output
        if self._held is None:
            if not self._enabled():
                return
            device = out.device()
            if device is None or out.muted(device) or not out.music():
                return
            now = out.volume(device)
            if now is None or now <= QUIET:
                return
            uid = out.uid(device)
            if not uid:
                return
            self._held, self._last = (device, now), now
            self._remember(uid, now)
        device, original = self._held
        self._fade(device, max(QUIET, original * LEVEL), True, FADE)

    def _restore(self, fade):
        device, original = self._held
        if self._fade(device, original, False, FADE if fade else 0):
            self._forget()

    def _fade(self, device, target, want, seconds):
        """False only when a newer request took over."""
        # Paced by the clock: macOS can stretch a short sleep to a fifth of a second.
        first, began = self._last, self._clock()
        while True:
            if self._want != want:
                return False
            now = self._output.volume(device)
            if now is None or abs(now - self._last) > 0.02:
                self._forget()  # unplugged, or someone changed it: theirs now
                return True
            part = min(1.0, (self._clock() - began + STEP) / seconds) if seconds else 1.0
            settled = self._output.set_volume(device, first + (target - first) * part)
            if settled is None:
                self._forget()
                return True
            self._last = settled
            self._save_level()
            if part == 1.0:
                return True
            self._sleep(STEP)

    # --- Surviving a crash ---

    def _remember(self, uid, original):
        self._note = {"uid": uid, "original": original, "level": original}
        self._save_level()

    def _save_level(self):
        if self._held:
            self._note["level"] = self._last
            self._defaults.setObject_forKey_(json.dumps(self._note), _KEY)

    def _forget(self):
        self._held = None
        self._defaults.removeObjectForKey_(_KEY)

    def _recover(self):
        with self._lock:
            raw = self._defaults.stringForKey_(_KEY)
            if not raw or self._held:
                return
            try:
                note = json.loads(str(raw))
                device = self._output.find(note["uid"])
                original, level = float(note["original"]), float(note["level"])
                now = self._output.volume(device) if device else None
                if now is not None and 0 <= original <= 1 and abs(now - level) <= 0.02:
                    self._output.set_volume(device, original)
            except (KeyError, TypeError, ValueError):
                pass
            self._defaults.removeObjectForKey_(_KEY)
