"""Helpers for enumerating and resolving audio input devices."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from threading import Lock, RLock

import CoreAudio as ca
import sounddevice as sd

from scrivo.preferences import CHANNELS

# A settings scan must not query PortAudio while recorder recovery reinitializes it.
_device_lock = RLock()
# A device refresh terminates PortAudio, closing *every* open stream. The
# app's recorder, test and refresh requests share this lease through close().
input_lease = Lock()


def _route_signature():
    """Observe live Core Audio routes without opening a microphone.

    PortAudio caches both the devices and their default when initialized.
    Device IDs stay in memory and are never logged or used as preferences.
    """
    signature = []
    try:
        for selector in (ca.kAudioHardwarePropertyDefaultInputDevice,
                         ca.kAudioHardwarePropertyDevices):
            address = ca.AudioObjectPropertyAddress(
                selector, ca.kAudioObjectPropertyScopeGlobal, ca.kAudioObjectPropertyElementMain)
            args = (ca.kAudioObjectSystemObject, address, 0, b"")
            status, size = ca.AudioObjectGetPropertyDataSize(*args, None)
            if status or not 0 < size <= 65536:
                return None
            status, length, data = ca.AudioObjectGetPropertyData(*args, size, None)
            if status or length != size:
                return None
            signature.append(bytes(data))
    except (AttributeError, TypeError, ValueError, OSError):
        return None
    return tuple(signature)


_route = _route_signature()


def refresh_changed_route():
    """Called under the input lease immediately before starting a take."""
    with _device_lock:
        current = _route_signature()
        if current is not None and current != _route:
            refresh_portaudio_device_list()


def scan_inputs():
    """Refresh on user interaction only. Never reset an active stream."""
    if not input_lease.acquire(blocking=False):
        return None
    try:
        devices = list_input_devices(refresh=True)
        return devices, get_default_input_device(devices)
    finally:
        input_lease.release()


@dataclass(frozen=True)
class AudioInputDevice:
    device_id: str
    name: str
    display_name: str
    index: int
    hostapi_name: str
    default_samplerate: int


def make_device_id(name: str, hostapi_name: str) -> str:
    if not hostapi_name:
        return name
    return f"{hostapi_name}::{name}"


def selected_name(selection):
    """Saved names are for local presentation only, never logs."""
    return str(selection).split("::", 1)[-1] if selection else None


def _query_devices():
    return list(sd.query_devices())


def _query_hostapis():
    return list(sd.query_hostapis())


def refresh_portaudio_device_list():
    """Force PortAudio to rebuild its device list after hot-plug changes."""
    global _route
    with _device_lock:
        before = _route_signature()
        _refresh_portaudio()
        _route = before


def _refresh_portaudio():
    terminate = getattr(sd, "_terminate", None)
    initialize = getattr(sd, "_initialize", None)
    if not callable(terminate) or not callable(initialize):
        return

    try:
        terminate()
    except Exception:
        # Best effort only; a fresh initialize still helps recover.
        pass

    initialize()


def _get_default_input_index() -> int | None:
    default_device = getattr(sd.default, "device", None)
    if isinstance(default_device, int) and default_device >= 0:
        return int(default_device)
    # sounddevice returns an _InputOutputPair, not a list or a tuple.
    try:
        index = int(default_device[0])
        if index >= 0:
            return index
    except (TypeError, ValueError, IndexError, KeyError):
        pass

    for hostapi in _query_hostapis():
        index = int(hostapi.get("default_input_device", -1))
        if index >= 0:
            return index
    return None


def _hostapi_name(device: dict, hostapis: list[dict]) -> str:
    index = int(device.get("hostapi", -1))
    if 0 <= index < len(hostapis):
        return str(hostapis[index].get("name", ""))
    return ""


def _supports_input(index: int, device: dict) -> bool:
    max_input_channels = int(device.get("max_input_channels", 0) or 0)
    if max_input_channels < CHANNELS:
        return False

    samplerate = float(device.get("default_samplerate", 0) or 0)
    if samplerate <= 0:
        return False

    try:
        sd.check_input_settings(
            device=index,
            samplerate=samplerate,
            channels=CHANNELS,
            dtype="int16",
        )
        return True
    except Exception:
        return False


def list_input_devices(refresh: bool = False) -> list[AudioInputDevice]:
    with _device_lock:
        return _list_input_devices(refresh)


def _list_input_devices(refresh):
    if refresh:
        refresh_portaudio_device_list()

    devices = _query_devices()
    hostapis = _query_hostapis()
    default_input_index = _get_default_input_index()

    usable_devices: list[tuple[int, dict, str]] = []
    for index, device in enumerate(devices):
        if not _supports_input(index, device):
            continue
        usable_devices.append((index, device, _hostapi_name(device, hostapis)))

    name_counts = Counter(str(device.get("name", "")) for _, device, _ in usable_devices)

    result = []
    for index, device, hostapi_name in usable_devices:
        name = str(device.get("name", f"Input {index}"))
        display_name = name
        if name_counts[name] > 1:
            suffix = hostapi_name or f"#{index}"
            display_name = f"{name} ({suffix})"
        if index == default_input_index:
            display_name = f"{display_name} [Default]"

        samplerate = int(round(float(device.get("default_samplerate", 0) or 0)))
        result.append(
            AudioInputDevice(
                device_id=make_device_id(name, hostapi_name),
                name=name,
                display_name=display_name,
                index=index,
                hostapi_name=hostapi_name,
                default_samplerate=samplerate,
            )
        )

    return result


def get_default_input_device(
    devices: list[AudioInputDevice] | None = None,
) -> AudioInputDevice | None:
    if devices is None:
        devices = list_input_devices()

    with _device_lock:
        default_input_index = _get_default_input_index()
    if default_input_index is None:
        return None

    for device in devices:
        if device.index == default_input_index:
            return device
    return None


def resolve_input_device(
    selection: str | None,
    devices: list[AudioInputDevice] | None = None,
) -> AudioInputDevice | None:
    if not selection:
        return None

    if devices is None:
        devices = list_input_devices()

    for device in devices:
        if selection == device.device_id:
            return device

    # Legacy preference values stored the plain device name.
    for device in devices:
        if selection == device.name:
            return device

    return None


def get_preferred_input_device(
    selection: str | None,
    devices: list[AudioInputDevice] | None = None,
) -> AudioInputDevice | None:
    if devices is None:
        devices = list_input_devices()

    selected = resolve_input_device(selection, devices)
    if selected is not None:
        return selected

    default_device = get_default_input_device(devices)
    if default_device is not None:
        return default_device

    if devices:
        return devices[0]

    return None
