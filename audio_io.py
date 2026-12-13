"""Decode any audio or video file to a mono 16 kHz float32 array, and cut silence.

Privacy: decode_bytes works on bytes in memory. Audio is piped to ffmpeg, so nothing
is written to disk. Some mp4 and m4a files cannot be read from a pipe. Only for those a
private temp file is used (in /dev/shm, which is RAM, when the system has it) and it is
deleted before the function returns.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

import config
from denoise import remove_noise

SR = config.SAMPLE_RATE
TIMEOUT_S = 60
FORMATS = "ogg,mp3,wav,w64,flac,aac,matroska,webm,mov,mp4,m4a,3gp,amr,aiff"


class AudioError(Exception):
    """The message is safe and friendly, it can be shown to the user."""


@lru_cache(maxsize=1)
def ffmpeg_exe() -> str:
    if config.FFMPEG_PATH:
        return config.FFMPEG_PATH
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise RuntimeError("ffmpeg not found. Install ffmpeg or: pip install imageio-ffmpeg") from exc


def _run_ffmpeg(source: str, data: bytes | None) -> np.ndarray:
    # The two whitelists stop a crafted playlist file from opening URLs or other files.
    allowed = "pipe" if data is not None else "file"
    cmd = [
        ffmpeg_exe(), "-v", "error", "-nostdin", "-protocol_whitelist", allowed,
        "-format_whitelist", FORMATS, "-i", source, "-map", "0:a:0", "-t", str(config.MAX_VOICE_SECONDS * 2),
        "-ac", "1", "-ar", str(SR), "-f", "f32le", "pipe:1",
    ]
    if data is not None:
        cmd.remove("-nostdin")
    try:
        done = subprocess.run(cmd, input=data, capture_output=True, timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired as exc:
        raise AudioError("This file took too long to read. Please try a shorter one.") from exc
    return np.frombuffer(done.stdout, dtype="<f4").copy()


def _clean(y: np.ndarray) -> np.ndarray:
    if y.size < SR // 10 or not np.all(np.isfinite(y)):
        raise AudioError("I could not read any sound in this file. Please send a voice message.")
    y = y - float(np.mean(y))
    peak = float(np.max(np.abs(y)))
    if peak < 2e-3:
        raise AudioError("This recording is silent. Please check your microphone and try again.")
    return (y * (0.95 / peak)).astype(np.float32)


def decode_bytes(data: bytes) -> np.ndarray:
    """Decode a whole file that is held in memory."""
    if not data:
        raise AudioError("This file is empty. Please send a voice message.")
    y = _run_ffmpeg("pipe:0", data)
    if y.size < SR // 10:
        ram = "/dev/shm" if os.path.isdir("/dev/shm") else None
        fd, path = tempfile.mkstemp(prefix="vt_", dir=ram)   # readable by this user only
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            y = _run_ffmpeg(path, None)
        finally:
            os.unlink(path)
    return _clean(y)


def decode(path: str | Path) -> np.ndarray:
    """Decode a file on disk (used by try_local.py and the tests)."""
    if not Path(path).is_file():
        raise AudioError(f"File not found: {path}")
    return _clean(_run_ffmpeg(str(path), None))


@dataclass(frozen=True)
class Voice:
    """The speech of one recording, without pauses."""
    clean: np.ndarray        # background noise removed
    snr: float               # voice to noise ratio in dB, below NOISY_DB the recording is noisy

    @property
    def noisy(self) -> bool:
        return self.snr < config.NOISY_DB


def _speech_mask(y: np.ndarray) -> np.ndarray:
    """True for every sample that belongs to speech."""
    frame = int(0.03 * SR)
    n = len(y) // frame
    if n == 0:
        raise AudioError("This recording is too short. Please record 10 to 20 seconds.")
    frames = y[: n * frame].reshape(n, frame)
    db = 20 * np.log10(np.sqrt(np.mean(frames ** 2, axis=1)) + 1e-7)
    # Speech sits well above the background noise and not far below the loudest parts.
    loud, floor = np.percentile(db, 95), np.percentile(db, 5)
    limit = max(loud - 32, min(floor + 8, loud - 14))
    # Keep 90 ms around every loud frame, so soft word endings survive.
    keep = np.convolve(db > limit, np.ones(7), mode="same") > 0
    mask = np.repeat(keep, frame)
    return np.pad(mask, (0, len(y) - len(mask)))


def find_voice(y: np.ndarray) -> Voice:
    """Remove noise and pauses, keep up to MAX_VOICE_SECONDS. Raise AudioError if there is too little speech."""
    y = y[: int(config.MAX_VOICE_SECONDS * 2 * SR)]
    clean, snr = remove_noise(y)
    mask = _speech_mask(clean)
    seconds = mask.sum() / SR
    if seconds < config.MIN_VOICE_SECONDS:
        raise AudioError(
            f"I only heard {seconds:.1f} seconds of speech. "
            "Please record 10 to 20 seconds in a quiet place."
        )
    clean = clean[mask][: int(config.MAX_VOICE_SECONDS * SR)]
    return Voice(clean * (0.95 / (np.abs(clean).max() + 1e-9)), snr)
