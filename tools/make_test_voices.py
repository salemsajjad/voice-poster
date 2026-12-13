"""Write two synthetic test voices to test_data/.

The voices are computer made (a pulse train through formant filters). No real person.
"""
import zlib
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import lfilter

SR = 16000
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "test_data"

# name: (pitch in Hz, vocal tract scale, breathiness, pitch movement in semitones, syllables per second)
PEOPLE = {
    "alice": (205, 1.16, 0.010, 2.5, 4.0),
    "dan":   (92, 0.90, 0.006, 1.8, 3.4),
}
VOWELS = [(730, 1090, 2440), (270, 2290, 3010), (300, 870, 2240), (530, 1840, 2480), (570, 840, 2410), (660, 1720, 2410)]


def speak(person, seconds, seed):
    pitch, tract, breath, move, rate = person
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    melody = move * (0.6 * np.sin(2 * np.pi * 0.31 * t + rng.uniform(0, 6)) + 0.4 * np.sin(2 * np.pi * 0.83 * t + rng.uniform(0, 6)))
    f0 = pitch * 2 ** (melody / 12)
    phase = np.cumsum(f0) / SR
    pulses = np.diff(np.floor(phase), prepend=0.0)
    source = lfilter([1], [1, -0.96], pulses) + breath * rng.standard_normal(n)
    out = np.zeros(n)
    step = int(SR / rate)
    for start in range(0, n, step):
        seg = source[start:start + step + 400]
        for k, f in enumerate(VOWELS[rng.integers(len(VOWELS))]):
            fc, bw = f * tract, 70 + 40 * k
            r = np.exp(-np.pi * bw / SR)
            seg = lfilter([1 - r], [1, -2 * r * np.cos(2 * np.pi * fc / SR), r * r], seg)
        env = np.hanning(len(seg)) ** 0.5
        seg = seg / (np.max(np.abs(seg)) + 1e-9) * env * rng.uniform(0.6, 1.0)
        if rng.random() < 0.12:
            seg = seg * 0.01                       # a short pause
        out[start:start + len(seg)] += seg[: n - start]
    out += 5e-4 * rng.standard_normal(n)
    return (0.8 * out / np.max(np.abs(out))).astype(np.float32)


def main(out=OUT):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for name, person in PEOPLE.items():
        user = f"user_like_{name}"
        sf.write(out / f"{user}.wav", speak(person, 12, zlib.crc32(user.encode())), SR)
    print(f"Test voices written to {out}")


if __name__ == "__main__":
    main()
