"""Remove steady background noise (fan, hum, street, hiss) from a recording.

The noise level of every frequency is learned from the quiet moments of the recording itself.
Then a Wiener filter turns each frequency down when it holds mostly noise, and leaves it alone
when it holds mostly voice. It cannot remove other people, music or a strong echo.
"""
from __future__ import annotations

import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.signal import butter, istft, sosfiltfilt, stft

import config

SR = config.SAMPLE_RATE
WINDOW, HOP = 512, 128               # 32 ms windows, 8 ms steps
FLOOR = 10 ** (-24 / 20)             # never turn down more than 24 dB, this avoids strange sounds
QUIET = 12                           # percent of the time that is surely without voice at a frequency


def _noise_power(power: np.ndarray) -> np.ndarray:
    """Noise power per frequency, from the quietest moments of each frequency."""
    frames = 15                                       # about 0.12 s
    smooth = uniform_filter1d(power, frames, axis=1, mode="nearest")
    low = np.percentile(smooth, QUIET, axis=1)
    # The quietest moments of a noise are below its average. This factor corrects it (measured with white noise).
    return uniform_filter1d(low * 1.55, 3)


def remove_noise(y: np.ndarray) -> tuple:
    """Return (clean audio, voice to noise ratio in dB)."""
    y = sosfiltfilt(butter(4, 55, "highpass", fs=SR, output="sos"), y)      # rumble below any voice
    _, _, z = stft(y, SR, nperseg=WINDOW, noverlap=WINDOW - HOP)
    power = np.abs(z) ** 2
    noise = _noise_power(power) + 1e-12
    post = power / noise[:, None]
    gain = np.empty_like(power)
    last = np.ones(len(noise))
    for t in range(power.shape[1]):
        # Mix of the last frame and this frame (Ephraim and Malah), this keeps the filter calm.
        prior = 0.96 * last + 0.04 * np.maximum(post[:, t] - 1, 0)
        g = prior / (1 + prior)
        gain[:, t] = g
        last = g * g * post[:, t]
    _, out = istft(z * np.maximum(gain, FLOOR), SR, nperseg=WINDOW, noverlap=WINDOW - HOP)
    out = np.pad(out, (0, max(0, len(y) - len(out))))[: len(y)]
    total = power.sum(0)
    loud = np.percentile(total, 80)
    snr = 10 * np.log10(max(loud - noise.sum(), 1e-12) / noise.sum())
    return out.astype(np.float32), float(snr)
