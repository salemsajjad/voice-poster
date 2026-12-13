"""Turn a voice into a small set of averaged numbers (a VoiceProfile).

The profile holds averages and smooth curves only. It has no audio, and speech or a
cloned voice cannot be rebuilt from it. It is the only thing the bot keeps in memory.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.signal import find_peaks, welch

import config
from audio_io import AudioError

SR = config.SAMPLE_RATE
F_LO, F_HI = 70.0, 7500.0
N_FREQ = 240
N_TIME = 160
MIN_PEAK_GAP = 0.17          # in decades


@dataclass(frozen=True)
class VoiceProfile:
    freqs: np.ndarray        # log spaced, Hz
    spectrum: np.ndarray     # 0..1 on the same grid
    peaks: list              # strongest frequencies in Hz, strongest first
    pitch: float             # median, Hz
    pitch_low: float         # 10th percentile
    pitch_high: float        # 90th percentile
    pitch_curve: np.ndarray  # N_TIME values, semitones around the median
    centroid: float          # Hz
    seconds: float           # seconds of speech


def _stretch(x: np.ndarray, n: int, sigma: float = 0.0) -> np.ndarray:
    if sigma:
        x = gaussian_filter1d(x, sigma)
    return np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(x)), x)


def analyze(y: np.ndarray) -> VoiceProfile:
    """y is the clean speech from audio_io.find_voice."""
    import librosa

    # Average spectrum (Fourier transform, Welch method) on a log frequency grid.
    f, p = welch(y, SR, nperseg=2048, noverlap=1024)
    freqs = np.geomspace(F_LO, F_HI, N_FREQ)
    level = np.interp(freqs, f, 10 * np.log10(p + 1e-14)) + 3 * np.log2(freqs / 500)  # tilt, as the ear hears
    level = gaussian_filter1d(level, 1.2)
    top = float(level.max())
    spectrum = np.clip((level - (top - 48)) / 48, 0, 1)

    idx, _ = find_peaks(spectrum, prominence=0.02)
    peaks: list = []
    for i in sorted(idx, key=lambda i: -spectrum[i]):
        if all(abs(np.log10(freqs[i] / q)) >= MIN_PEAK_GAP for q in peaks):
            peaks.append(float(freqs[i]))
        if len(peaks) == 5:
            break

    # Pitch over time.
    hop = 256
    f0, voiced, _ = librosa.pyin(y, fmin=60, fmax=520, sr=SR, frame_length=1024, hop_length=hop)
    good = f0[voiced & np.isfinite(f0)]
    if good.size < 12:
        raise AudioError("I could not hear a clear voice. Please speak normally, without music.")
    low, mid, high = (float(v) for v in np.percentile(good, [10, 50, 90]))
    t = np.arange(len(f0))
    ok = voiced & np.isfinite(f0)
    semis = 12 * np.log2(np.interp(t, t[ok], f0[ok]) / mid)
    pitch_curve = _stretch(np.clip(semis, -12, 12), N_TIME, 6)

    # Balance point of the sound, loud moments count more.
    spec = np.abs(librosa.stft(y, n_fft=1024, hop_length=hop))
    rms = np.sqrt(np.mean(spec ** 2, axis=0))
    bins = np.fft.rfftfreq(1024, 1 / SR)
    cent = (bins[:, None] * spec).sum(0) / (spec.sum(0) + 1e-9)
    centroid = float(np.average(cent, weights=rms + 1e-9))

    return VoiceProfile(
        freqs=freqs, spectrum=spectrum, peaks=peaks,
        pitch=mid, pitch_low=low, pitch_high=max(high, low * 1.001),
        pitch_curve=pitch_curve,
        centroid=centroid,
        seconds=len(y) / SR,
    )
