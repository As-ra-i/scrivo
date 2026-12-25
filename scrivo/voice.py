"""Tell a voice from silence or noise, in any language."""

import numpy as np


def _voiced_pitch(frames):
    """Normalized autocorrelation peaks, about 68 to 390 Hz at 16 kHz."""
    # A 720-sample window plus the largest lag fits a 1024-point FFT.
    spectrum = np.fft.rfft(frames, n=1024)
    corr = np.fft.irfft(spectrum.real ** 2 + spectrum.imag ** 2, n=1024)
    power = np.pad(np.cumsum(frames * frames, axis=1), ((0, 0), (1, 0)))
    delays = np.arange(40, 238)
    energy = power[:, 720 - delays] + power[:, [-1]] - power[:, delays]
    score = 2 * corr[:, 40:238] / np.maximum(energy, 1e-9)
    peaks = (score[:, 1:-1] > score[:, :-2]) & (score[:, 1:-1] >= score[:, 2:])
    # Prefer the earliest strong peak to reduce pitch-halving errors.
    weighted = np.where(peaks, score[:, 1:-1] - .00065 * delays[1:-1], -1)
    lag = np.argmax(weighted, axis=1) + 1
    good = peaks.any(axis=1) & (score[np.arange(len(frames)), lag] > .62)
    return np.where(good, 16000 / delays[lag], 0.)


def has_voice(audio) -> bool:
    """Whether mono 16 kHz float audio holds at least a moment of voiced sound."""
    x = np.asarray(audio)
    if x.ndim != 1 or len(x) < 3200 or not np.isfinite(x).all():
        return False
    x = x[:128000]  # a spoken trigger is short; bounds the work on long takes
    frames = np.lib.stride_tricks.sliding_window_view(x, 720)[::160].astype(np.float32)
    frames -= frames.mean(axis=1, keepdims=True)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    active = np.flatnonzero(rms > max(.001, np.percentile(rms, 95) * .042))
    voiced = sum(np.count_nonzero(_voiced_pitch(frames[active[i:i + 96]]))
                 for i in range(0, len(active), 96))
    return voiced >= 8
