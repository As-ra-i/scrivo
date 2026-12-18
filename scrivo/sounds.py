"""Dictation cues and system sound playback using NSSound."""

import io
import os
import wave
from functools import lru_cache

import numpy as np
from AppKit import NSData, NSSound

SYSTEM_SOUNDS_DIR = "/System/Library/Sounds"
CUES = {
    "Scrivo Rise": (440, 659.255),
    "Scrivo Fall": (659.255, 440),
    "Classic Fall": (587.33, 392),
}


@lru_cache(maxsize=len(CUES))
def cue_data(name):
    """Render the cue with a soft attack and silent endpoints."""
    rate = 44100
    gap = int(rate * 0.066)
    t = np.arange(int(rate * 0.156)) / rate
    signal = np.zeros(len(t) + gap)
    attack = np.sin(np.minimum(t / 0.009, 1) * np.pi / 2) ** 2
    envelope = attack * np.exp(-t / 0.061) * np.cos(t / t[-1] * np.pi / 2) ** 2
    for index, hz in enumerate(CUES[name]):
        phase = 2 * np.pi * hz * t
        note = np.sin(phase) + 0.11 * np.sin(phase * 2) + 0.04 * np.sin(phase * 3)
        samples = envelope * note
        if name == "Scrivo Fall" and index == 0:
            # Finish E before A starts. Keep the attack and ease the last
            # 40 ms to silence so the two notes meet without a click.
            samples = samples[:gap]
            fade = np.clip((t[:gap] - 0.026) / (t[gap - 1] - 0.026), 0, 1)
            samples *= np.cos(fade * np.pi / 2) ** 2
        start = index * gap
        signal[start:start + len(samples)] += samples * (0.8 if index == 0 else 1)
    data = io.BytesIO()
    with wave.open(data, "wb") as out:
        out.setparams((1, 2, rate, 0, "NONE", ""))
        out.writeframes((signal * 7200).astype("<i2").tobytes())
    return data.getvalue()


def is_custom_path(name: str) -> bool:
    """Return True if name is a file path rather than a system sound name."""
    return "/" in name


def list_system_sounds() -> list[str]:
    """Return sorted list of macOS system sound names (without extension)."""
    if not os.path.isdir(SYSTEM_SOUNDS_DIR):
        return []
    names = []
    for entry in os.listdir(SYSTEM_SOUNDS_DIR):
        if entry.endswith(".aiff"):
            names.append(entry[:-5])  # strip .aiff
    return sorted(names)


def play(name: str, volume: float = 1.0):
    """Play a sound by system name or file path, at the given volume (0.0-1.0)."""
    if name in CUES:
        raw = cue_data(name)
        sound = NSSound.alloc().initWithData_(NSData.dataWithBytes_length_(raw, len(raw)))
    elif is_custom_path(name):
        sound = NSSound.alloc().initWithContentsOfFile_byReference_(name, True)
    else:
        shared = NSSound.soundNamed_(name)
        if shared is None:
            return
        sound = shared.copy()
    if sound is None:
        return
    sound.setVolume_(volume)
    sound.play()
